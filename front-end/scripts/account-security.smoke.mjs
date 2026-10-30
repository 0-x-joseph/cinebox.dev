import assert from "node:assert/strict";
import { chromium } from "playwright";

const base = process.env.TEST_BASE_URL || "http://localhost:3000";
const browser = await chromium.launch({ headless: true });
try {
  const context = await browser.newContext();
  await context.addCookies([{ name: "csrftoken", value: "test-csrf", url: base }]);
  const profile = {
    id: "security-test",
    username: "cinefan",
    email: "cinefan@example.com",
    display_name: "Cinefan",
    first_name: "",
    last_name: "",
    avatar: null,
    bio: "",
    timezone: "UTC",
    language: "en",
    is_private: false,
    created_at: "2026-01-01",
  };
  let refreshed = false;
  let enabled = false;
  let keys = [];
  const calls = [];
  await context.route("**/backend/api/v1/**", async (route) => {
    const request = route.request();
    const path = new URL(request.url()).pathname.replace(/\/$/, "");
    assert.equal(request.headers().authorization, undefined);
    if (request.method() !== "GET") assert.equal(request.headers()["x-csrftoken"], "test-csrf");
    calls.push(path);
    let data = [];
    if (path.endsWith("/auth/token/refresh")) {
      assert.equal(request.postData(), null);
      refreshed = true;
      data = {};
    }
    if (path.endsWith("/users/me")) {
      if (!refreshed)
        return route.fulfill({ status: 401, json: { detail: "Access cookie expired" } });
      data = profile;
    }
    if (path.endsWith("/mfa/status")) data = { mfa_enabled: enabled };
    if (path.endsWith("/mfa/totp/activate")) {
      if (request.method() === "GET")
        data = { secret: "TESTSETUPKEY", activation_token: "setup-token", qr_code_data_uri: "" };
      else {
        assert.deepEqual(request.postDataJSON(), {
          activation_token: "setup-token",
          code: "123456",
        });
        enabled = true;
        data = { recovery_codes: ["recovery-one", "recovery-two"] };
      }
    }
    if (path.endsWith("/mfa/totp/deactivate")) {
      enabled = false;
      data = {};
    }
    if (path.endsWith("/passkeys")) data = keys;
    if (path.endsWith("/passkeys/register/begin"))
      data = {
        challenge: "AQIDBAUGBwgJCgsMDQ4PEBESExQVFhcYGRobHB0eHyA",
        rp: { id: "localhost", name: "CineBox" },
        user: { id: "dGVzdA", name: profile.username, displayName: profile.display_name },
        pubKeyCredParams: [{ type: "public-key", alg: -7 }],
        authenticatorSelection: { userVerification: "required" },
      };
    if (path.endsWith("/passkeys/register/complete")) {
      const payload = request.postDataJSON();
      assert(payload.credential.response.attestationObject);
      assert.equal(payload.name, "My laptop");
      keys = [{ id: 1, name: payload.name }];
      data = keys[0];
    }
    if (path.endsWith("/passkeys/1") && request.method() === "DELETE") {
      keys = [];
      return route.fulfill({ status: 204 });
    }
    await route.fulfill({ json: { data } });
  });
  const page = await context.newPage();
  const cdp = await context.newCDPSession(page);
  await cdp.send("WebAuthn.enable");
  await cdp.send("WebAuthn.addVirtualAuthenticator", {
    options: {
      protocol: "ctap2",
      transport: "internal",
      hasResidentKey: true,
      hasUserVerification: true,
      isUserVerified: true,
      automaticPresenceSimulation: true,
    },
  });
  await page.goto(`${base}/profile`);
  const skip = page.getByRole("button", { name: /Skip intro/ });
  if (await skip.count()) await skip.click();
  await page.getByRole("button", { name: "Set up authenticator", exact: true }).click();
  await page.getByText("TESTSETUPKEY", { exact: true }).waitFor();
  await page.getByLabel("Authenticator code", { exact: true }).fill("123456");
  await page.getByRole("button", { name: "Enable authenticator", exact: true }).click();
  await page.getByRole("status").filter({ hasText: "Authenticator enabled" }).waitFor();
  await page.getByText("recovery-one", { exact: false }).waitFor();
  await page.getByRole("button", { name: "Hide recovery codes", exact: true }).click();
  assert.equal(await page.getByText("recovery-one", { exact: false }).count(), 0);
  await page.getByLabel("Name for your new passkey").fill("My laptop");
  await page.getByRole("button", { name: "Add a passkey", exact: true }).click();
  await page.getByRole("status").filter({ hasText: "Passkey added" }).waitFor();
  page.on("dialog", (dialog) => dialog.accept());
  await page.locator("#security").getByRole("button", { name: "Remove", exact: true }).click();
  await page.getByRole("status").filter({ hasText: "Passkey removed" }).waitFor();
  await page.getByLabel("Authenticator code", { exact: true }).fill("654321");
  await page.getByRole("button", { name: "Disable authenticator", exact: true }).click();
  await page.getByRole("status").filter({ hasText: "Authenticator disabled" }).waitFor();
  await page.setViewportSize({ width: 390, height: 844 });
  assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
  assert(calls.some((path) => path.endsWith("/passkeys/register/complete")));
  assert(calls.some((path) => path.endsWith("/auth/token/refresh")));
  console.log(
    "PASS: MFA enrollment, recovery-code visibility, virtual passkey enrollment/removal, MFA disable, CSRF, mobile layout",
  );
} finally {
  await browser.close();
}
