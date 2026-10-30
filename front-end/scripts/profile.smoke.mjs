// PLAYWRIGHT_MODULE=/path/to/playwright node scripts/profile.smoke.mjs
import assert from "node:assert/strict";
const { chromium } = await import(
  process.env.PLAYWRIGHT_MODULE ? `${process.env.PLAYWRIGHT_MODULE}/index.mjs` : "playwright"
);
const browser = await chromium.launch({
  ...(process.env.BROWSER_PATH ? { executablePath: process.env.BROWSER_PATH } : {}),
  headless: true,
});
const base = process.env.TEST_BASE_URL || "http://localhost:3000";
const profile = {
  id: 1,
  username: "taha",
  display_name: "Taha Raouf",
  email: "taha@example.com",
  first_name: "Taha",
  last_name: "Raouf",
  bio: "Somewhere between a great thriller and one more episode. Always looking for the next film that stays with me.",
  avatar: null,
  timezone: "Africa/Casablanca",
  language: "en",
  is_private: false,
  is_verified: true,
  followers_count: 128,
  following_count: 64,
  created_at: "2026-09-01T12:00:00Z",
};
let refreshes = 0;
let patches = 0;
const photo = Buffer.from(
  "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+a1ZkAAAAASUVORK5CYII=",
  "base64",
);
try {
  const context = await browser.newContext();
  await context.addCookies([{ name: "csrftoken", value: "test-csrf", url: base }]);
  await context.route("**/backend/api/v1/auth/token/refresh/**", (route) => {
    refreshes++;
    return route.fulfill({ json: { data: {} } });
  });
  await context.route("**/backend/api/v1/auth/mfa/status{,/**}", (route) =>
    route.fulfill({ json: { data: { mfa_enabled: false } } }),
  );
  await context.route("**/backend/api/v1/auth/passkeys{,/**}", (route) =>
    route.fulfill({ json: { data: [] } }),
  );
  await context.route("**/backend/media/avatars/test.png", (route) =>
    route.fulfill({ contentType: "image/png", body: photo }),
  );
  await context.route("**/backend/api/v1/users/**", async (route) => {
    const req = route.request();
    const path = new URL(req.url()).pathname.replace(/\/$/, "");
    if (refreshes === 0) return route.fulfill({ status: 401, json: { detail: "Expired" } });
    if (path.endsWith("/hidden")) return route.fulfill({ status: 204 });
    if (path.endsWith("/missing"))
      return route.fulfill({ status: 404, json: { message: "Not found" } });
    if (req.method() === "PATCH") {
      patches++;
      assert.match(req.headers()["content-type"], /^multipart\/form-data; boundary=/);
      const body = req.postData() || "";
      if (body.includes("taken-name"))
        return route.fulfill({
          status: 400,
          json: {
            success: false,
            errors: { username: ["A user with that username already exists."] },
          },
        });
      for (const key of [
        "display_name",
        "username",
        "email",
        "bio",
        "timezone",
        "language",
        "is_private",
      ]) {
        const match = body.match(new RegExp(`name="${key}"\\r\\n\\r\\n([^]*?)\\r\\n--`));
        if (match) profile[key] = key === "is_private" ? match[1] === "true" : match[1];
      }
      if (body.includes('filename="test.png"')) profile.avatar = "/media/avatars/test.png";
      return route.fulfill({
        json: { success: true, data: { message: "User updated successfully" } },
      });
    }
    return route.fulfill({
      json: {
        success: true,
        data: path.endsWith("/me")
          ? profile
          : {
              username: profile.username,
              display_name: profile.display_name,
              avatar: null,
              bio: profile.bio,
              timezone: profile.timezone,
              followers_count: 128,
              following_count: 64,
            },
      },
    });
  });
  const page = await context.newPage();
  page.setDefaultTimeout(15000);
  const errors = [];
  page.on("pageerror", (error) => errors.push(error.message));
  await page.goto(`${base}/profile`);
  await page.getByLabel("Display name", { exact: true }).waitFor();
  assert.equal(await page.getByLabel("Display name", { exact: true }).inputValue(), "Taha Raouf");
  assert.equal(refreshes, 1);
  const profileToggle = page.getByRole("button", { name: "Toggle profile menu" });
  await profileToggle.click();
  await page.getByRole("link", { name: "Manage profile" }).waitFor();
  assert.equal(await profileToggle.getAttribute("aria-expanded"), "true");
  await page.keyboard.press("Escape");
  assert.equal(await profileToggle.getAttribute("aria-expanded"), "false");
  for (const width of [320, 768, 1024, 1440]) {
    await page.setViewportSize({ width, height: 1100 });
    assert(
      await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth),
      `Overflow at ${width}px`,
    );
  }
  await page.screenshot({ path: "/tmp/cinebox-profile-desktop.png", fullPage: true });
  await page.getByLabel("Display name", { exact: true }).fill("Taha at CineBox");
  await page.getByRole("button", { name: "Save changes", exact: true }).click();
  await page.getByText("Your changes are saved.", { exact: true }).waitFor();
  assert.equal(profile.display_name, "Taha at CineBox");
  assert.equal(patches, 1);
  await page.reload();
  await page.getByLabel("Display name", { exact: true }).waitFor();
  assert.equal(
    await page.getByLabel("Display name", { exact: true }).inputValue(),
    "Taha at CineBox",
  );
  await page.getByLabel("Username", { exact: true }).fill("taken-name");
  await page.getByRole("button", { name: "Save changes", exact: true }).click();
  await page.getByText("A user with that username already exists.").waitFor();
  assert.equal(await page.getByLabel("Username", { exact: true }).inputValue(), "taken-name");
  await page.getByRole("button", { name: "Discard changes" }).click();
  assert.equal(await page.getByLabel("Username", { exact: true }).inputValue(), "taha");
  await page
    .locator('input[type="file"]')
    .setInputFiles({ name: "invalid.txt", mimeType: "text/plain", buffer: Buffer.from("invalid") });
  await page.getByText("Choose a JPG, PNG or WebP image smaller than 5 MB.").waitFor();
  await page
    .locator('input[type="file"]')
    .setInputFiles({ name: "test.png", mimeType: "image/png", buffer: photo });
  await page.getByRole("button", { name: "Save changes", exact: true }).click();
  await page.getByText("Your changes are saved.", { exact: true }).waitFor();
  assert.equal(profile.avatar, "/media/avatars/test.png");
  await page.reload();
  await page.getByRole("img", { name: "Your profile photo" }).waitFor();
  assert.equal(
    new URL(await page.getByRole("img", { name: "Your profile photo" }).getAttribute("src"), base)
      .pathname,
    "/backend/media/avatars/test.png",
  );
  await page.getByRole("switch").check();
  await page.getByRole("button", { name: "Save changes", exact: true }).click();
  await page.getByText("Your changes are saved.", { exact: true }).waitFor();
  assert.equal(profile.is_private, true);
  await page.setViewportSize({ width: 390, height: 844 });
  await page.screenshot({ path: "/tmp/cinebox-profile-mobile.png", fullPage: true });
  await page.getByRole("link", { name: "Public profile", exact: true }).click();
  await page.getByRole("heading", { name: "Taha at CineBox", exact: true }).waitFor();
  assert.equal(await page.getByText("taha@example.com").count(), 0);
  await page.goto(`${base}/users/hidden`);
  await page.getByRole("heading", { name: "This profile is private." }).waitFor();
  await page.goto(`${base}/users/missing`);
  await page.getByText("This profile couldn’t be found.").waitFor();
  const guest = await browser.newContext({ reducedMotion: "reduce" });
  const guestPage = await guest.newPage();
  await guestPage.goto(`${base}/profile`);
  await guestPage.getByRole("link", { name: "Sign in to continue" }).waitFor();
  assert.equal(await guestPage.getByRole("dialog").count(), 0);
  assert.deepEqual(errors, []);
  console.log(
    "PASS: token refresh, profile load/save/persistence, avatar upload/validation, privacy update, validation/discard, public/private/missing profiles, guest access, responsive widths, cookie sessions and reduced motion.",
  );
} finally {
  await browser.close();
}
