import assert from "node:assert/strict";
import { chromium } from "playwright";

const base = process.env.TEST_BASE_URL || "http://localhost:3000";
const browser = await chromium.launch({ headless: true });
try {
  const context = await browser.newContext({ reducedMotion: "reduce" });
  await context.addCookies([{ name: "csrftoken", value: "test-csrf", url: base }]);
  const page = await context.newPage();
  await page.route("**/backend/api/v1/users/me{,/**}", (route) =>
    route.fulfill({ status: 401, json: { detail: "Guest" } }),
  );
  const calls = [];
  let loginResult = null;
  let failure = null;
  let failureStatus = 400;
  await page.route("**/backend/api/v1/auth/**", async (route) => {
    const path = new URL(route.request().url()).pathname;
    if (path.includes("/token/refresh"))
      return route.fulfill({ status: 401, json: { detail: "Guest" } });
    const body = route.request().postDataJSON();
    assert.equal(route.request().headers()["x-csrftoken"], "test-csrf");
    assert.equal(route.request().headers().authorization, undefined);
    calls.push({ path, body });
    assert.equal(route.request().method(), "POST");
    await route.fulfill({
      status: failure ? failureStatus : 200,
      json:
        failure ||
        (loginResult && (path.endsWith("/token/") || path.endsWith("/mfa/verify/"))
          ? { data: loginResult }
          : { data: { detail: "OK" } }),
    });
  });
  const click = (name) => page.getByRole("button", { name, exact: true }).click();
  const status = (text) => page.getByRole("status").filter({ hasText: text }).waitFor();
  await page.goto(`${base}/login`);
  assert.equal(
    await page.getByRole("button", { name: "Resend verification email", exact: true }).count(),
    0,
  );
  await click("Create an account");
  await click("Create account");
  assert.equal(calls.length, 0);
  await page.getByLabel("Username", { exact: true }).fill("cinefan");
  await page.getByLabel("Email address").fill("cinefan@example.com");
  await page.getByLabel("Password", { exact: true }).fill("Cinema-test-123!");
  await page.getByLabel("Confirm password", { exact: true }).fill("different");
  await click("Create account");
  assert.equal(calls.length, 0);
  await page.getByLabel("Confirm password", { exact: true }).fill("Cinema-test-123!");
  failure = { email: ["This email is already registered."] };
  await click("Create account");
  await page.getByRole("alert").filter({ hasText: "already registered" }).waitFor();
  failure = null;
  await click("Create account");
  await status("Check your inbox");
  assert.deepEqual(calls.at(-1), {
    path: "/backend/api/v1/auth/register/",
    body: {
      username: "cinefan",
      email: "cinefan@example.com",
      password1: "Cinema-test-123!",
      password2: "Cinema-test-123!",
    },
  });
  assert.equal(await page.evaluate(() => localStorage.getItem("access_token")), null);
  assert.equal(
    await page.getByLabel("Email address").count(),
    0,
    "Successful registration shows an inbox screen, not another email form",
  );
  await click("Resend verification email");
  await status("new verification email");
  assert.deepEqual(calls.at(-1), {
    path: "/backend/api/v1/auth/register/resend-email/",
    body: { email: "cinefan@example.com" },
  });

  const verificationKey = "Nw:1xBwmv:example-Signed_Key";
  await page.goto(`${base}/email/confirm/${verificationKey}`);
  failure = { detail: "Verification link expired." };
  await click("Verify email");
  await page.getByRole("alert").filter({ hasText: "expired" }).waitFor();
  failure = null;
  await click("Verify email");
  await status("Email verified");
  assert.deepEqual(calls.at(-1), {
    path: "/backend/api/v1/auth/register/verify-email/",
    body: { key: verificationKey },
  });
  await page.goto(`${base}/email/confirm/${encodeURIComponent(verificationKey)}`);
  failure = { errors: { detail: "Not found." } };
  failureStatus = 404;
  await click("Verify email");
  await page.getByRole("alert").filter({ hasText: "invalid, expired, or already used" }).waitFor();
  assert.equal(calls.at(-1).body.key, verificationKey);
  failure = null;
  failureStatus = 400;
  await click("Verify email");
  await status("Email verified");
  await click("Forgot password?");
  await page.getByLabel("Email address").fill("cinefan@example.com");
  await click("Send reset link");
  await status("If an account exists");
  assert.deepEqual(calls.at(-1), {
    path: "/backend/api/v1/auth/password/reset/",
    body: { email: "cinefan@example.com" },
  });
  assert.equal(await page.getByLabel("Reset token").count(), 0);

  // Existing sessions must not bypass email callback pages.
  await page.evaluate(() => {
    localStorage.setItem("access_token", "existing");
    localStorage.setItem("refresh_token", "existing");
  });
  await page.goto(`${base}/password-reset/confirm/MQ/test-token`);
  await page.getByLabel("New password", { exact: true }).fill("New-cinema-123!");
  await page.getByLabel("Confirm password", { exact: true }).fill("New-cinema-123!");
  failure = { errors: { token: ["Reset link expired."] } };
  await click("Update password");
  await page.getByRole("alert").filter({ hasText: "reset link is invalid or expired" }).waitFor();
  failure = { new_password1: ["This password is too common."] };
  await click("Update password");
  await page.getByRole("alert").filter({ hasText: "too common" }).waitFor();
  failure = null;
  await click("Update password");
  await status("Password updated");
  assert.deepEqual(calls.at(-1), {
    path: "/backend/api/v1/auth/password/reset/confirm/",
    body: {
      uid: "MQ",
      token: "test-token",
      new_password1: "New-cinema-123!",
      new_password2: "New-cinema-123!",
    },
  });
  await page.evaluate(() => localStorage.clear());
  await page.goto(`${base}/login`);
  await page.getByLabel("Username", { exact: true }).fill("cinefan");
  await page.getByLabel("Password", { exact: true }).fill("New-cinema-123!");
  for (const [code, detail, expected] of [
    [
      401,
      "No active account found with the given credentials",
      "username or password is not correct",
    ],
    [429, "Request was throttled.", "Too many attempts"],
    [503, "Internal database error", "temporarily unavailable"],
  ]) {
    failureStatus = code;
    failure = { success: false, errors: { detail }, meta: { request_id: "internal-id" } };
    await click("Sign in");
    await page.getByRole("alert").filter({ hasText: expected }).waitFor();
    assert.equal(await page.getByText("internal-id").count(), 0);
  }
  failure = null;
  await click("Sign in");
  await page.getByRole("alert").filter({ hasText: "invalid response" }).waitFor();
  assert.equal(await page.evaluate(() => localStorage.getItem("access_token")), null);
  await page.setViewportSize({ width: 390, height: 844 });
  assert.equal(
    await page.getByRole("button", { name: "Resend verification email", exact: true }).count(),
    0,
  );
  assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
  await click("Create an account");
  await page.getByLabel("Email address").fill("cinefan@example.com");
  await page.getByLabel("Password", { exact: true }).fill("Cinema-test-123!");
  await page.getByLabel("Confirm password", { exact: true }).fill("Cinema-test-123!");
  failure = { detail: "An unexpected error occurred. Please try again later." };
  failureStatus = 500;
  await click("Create account");
  await page.getByRole("alert").filter({ hasText: "may already have been created" }).waitFor();
  assert.equal(await page.getByRole("heading", { name: "Check your email" }).count(), 0);
  await click("Resend verification email");
  await click("Resend verification email");
  await page
    .getByRole("alert")
    .filter({ hasText: "could not send the verification email" })
    .waitFor();
  failure = null;
  await click("Resend verification email");
  await page.getByRole("heading", { name: "Check your email" }).waitFor();
  await page.goto(`${base}/login`);
  await page.getByLabel("Username", { exact: true }).fill("cinefan");
  await page.getByLabel("Password", { exact: true }).fill("Cinema-test-123!");
  loginResult = { mfa_required: true, ephemeral_token: "temporary-mfa-challenge" };
  await click("Sign in");
  await page.getByRole("heading", { name: "Verify your sign-in" }).waitFor();
  assert.equal(await page.getByRole("heading", { name: "You are in." }).count(), 0);
  await page.getByLabel("Authentication code", { exact: true }).fill("123456");
  loginResult = { user: { pk: "cookie-user", username: "cinefan" } };
  await click("Verify sign-in");
  await page.getByRole("heading", { name: "You are in." }).waitFor();
  assert.deepEqual(calls.at(-1).body, {
    ephemeral_token: "temporary-mfa-challenge",
    code: "123456",
  });
  assert.equal(await page.evaluate(() => localStorage.getItem("access_token")), null);
  assert.equal(await page.evaluate(() => localStorage.getItem("refresh_token")), null);
  console.log(
    "PASS: registration, validation, resend, verification, reset emails, callback links, expired links, password errors, malformed login response, mobile layout",
  );
} finally {
  await browser.close();
}
