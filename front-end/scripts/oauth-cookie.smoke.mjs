// Requires the running backend with Google and 42 configured. No provider login occurs.
import assert from "node:assert/strict";
import { chromium } from "playwright";

const base = process.env.TEST_BASE_URL || "http://localhost:3000";
const browser = await chromium.launch({ headless: true });
try {
  for (const provider of ["google", "42"]) {
    const context = await browser.newContext();
    await context.addCookies([
      { name: "sessionid", value: "obsolete-root-session", url: base, httpOnly: true },
      {
        name: "sessionid",
        value: "obsolete-api-session",
        domain: new URL(base).hostname,
        path: "/api/v1/auth/",
        httpOnly: true,
      },
    ]);
    const page = await context.newPage();
    await page.route(
      provider === "google" ? "https://accounts.google.com/**" : "https://api.intra.42.fr/**",
      (route) => route.fulfill({ body: "Provider navigation intercepted" }),
    );
    await page.goto(`${base}/backend/api/v1/auth/social/${provider}/login`);
    const state = new URL(page.url()).searchParams.get("state");
    assert(state, `${provider} must start an OAuth flow`);
    const sessions = (await context.cookies()).filter((cookie) => cookie.name === "sessionid");
    assert.equal(sessions.length, 1, "Legacy cookies must not shadow the OAuth session");
    assert.equal(sessions[0].path, "/backend/api/v1/auth/");
    assert(sessions[0].httpOnly);
    // Exercise a provider error without sending an authorization code or exchanging tokens.
    await page.goto(
      `${base}/backend/api/v1/auth/social/${provider}/login/callback?state=${encodeURIComponent(state)}&error=server_error`,
    );
    await page.getByRole("alert").filter({ hasText: "cancelled or unavailable" }).waitFor();
    assert.equal(new URL(page.url()).pathname, "/login");
    await context.close();
  }
  console.log(
    "PASS: Google/42 redirects, legacy session-cookie removal, scoped HttpOnly session, provider-error return",
  );
} finally {
  await browser.close();
}
