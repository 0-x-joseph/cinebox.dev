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
  await page.route("**/auth/token/refresh{,/**}", (route) =>
    route.fulfill({ status: 401, json: { detail: "Guest" } }),
  );
  await page.goto(`${base}/login`);
  await page.getByRole("button", { name: "Continue with Google" }).waitFor();
  await page.getByRole("button", { name: "Continue with 42", exact: true }).waitFor();
  await page.getByRole("button", { name: "Create an account", exact: true }).click();
  await page.getByRole("heading", { name: "Join CineBox" }).waitFor();
  await page.getByRole("button", { name: "Continue with Google" }).waitFor();
  await page.setViewportSize({ width: 390, height: 844 });
  assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
  await page.screenshot({ path: "/tmp/cinebox-social-auth.png", fullPage: true });

  for (const provider of ["google", "42"]) {
    await page.goto(`${base}/login?next=/profile`);
    await page.route(`**/auth/social/${provider}/login{,/**}`, (route) =>
      route.fulfill({ contentType: "text/html", body: "Provider redirect" }),
    );
    await page
      .getByRole("button", {
        name: `Continue with ${provider === "google" ? "Google" : "42"}`,
        exact: true,
      })
      .click();
    await page.waitForURL((url) => url.pathname.includes(`/social/${provider}/login`));
    assert.equal(
      await page.evaluate(() => sessionStorage.getItem("social_return_path")),
      "/profile",
    );
    await page.unroute(`**/auth/social/${provider}/login{,/**}`);
  }

  await page.goto(`${base}/login?social=error`);
  await page.getByRole("alert").filter({ hasText: "cancelled or unavailable" }).waitFor();
  await page.goto(`${base}/login?social=incomplete`);
  await page.getByRole("alert").filter({ hasText: "could not complete registration" }).waitFor();

  let exchanges = 0;
  let fail = true;
  await page.route("**/auth/session{,/**}", async (route) => {
    exchanges++;
    assert.equal(route.request().method(), "POST");
    assert.equal(route.request().headers()["x-csrftoken"], "test-csrf");
    assert(route.request().headers().cookie.includes("csrftoken=test-csrf"));
    await route.fulfill({
      status: fail ? 401 : 200,
      json: fail
        ? { detail: "Your social sign-in session could not be completed. Please try again." }
        : { data: { user: { id: "1", username: "social-user" } } },
    });
  });
  await page.goto(`${base}/login?social=callback`);
  await page.getByRole("alert").filter({ hasText: "could not be completed" }).waitFor();
  assert.equal(await page.evaluate(() => localStorage.getItem("access_token")), null);
  fail = false;
  await page.evaluate(() => sessionStorage.setItem("social_return_path", "/profile"));
  await page.route(`${base}/profile`, (route) =>
    route.fulfill({ contentType: "text/html", body: "Profile" }),
  );
  await page.goto(`${base}/login?social=callback`);
  await page.getByRole("heading", { name: "You are in." }).waitFor();
  assert.equal(await page.evaluate(() => localStorage.getItem("access_token")), null);
  assert.equal(await page.evaluate(() => localStorage.getItem("refresh_token")), null);
  await page.waitForURL(`${base}/profile`);
  assert.equal(exchanges, 2, "Exchange once per callback, including React Strict Mode");
  console.log(
    "PASS: provider buttons, mobile layout, redirects, cancellation, incomplete signup, CSRF, expired session, cookie-only session response and return destination",
  );
} finally {
  await browser.close();
}
