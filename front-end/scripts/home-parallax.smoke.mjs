import assert from "node:assert/strict";
import { chromium } from "playwright";
const browser = await chromium.launch();
try {
  for (const reducedMotion of ["no-preference", "reduce"]) {
    const context = await browser.newContext({ reducedMotion });
    await context.route("**/backend/api/v1/**", (route) => {
      const path = new URL(route.request().url()).pathname;
      return route.fulfill({
        json: {
          success: true,
          data: path.includes("/users/me")
            ? { id: 42, username: "tester" }
            : path.includes("/for-you")
              ? { results: [] }
              : [],
        },
      });
    });
    const page = await context.newPage(),
      errors = [];
    page.on("pageerror", (e) => errors.push(e.message));
    await page.goto(`${process.env.TEST_BASE_URL || "http://localhost:3000"}/home`);
    await page.locator('[data-parallax-layer="1"]').waitFor({ state: "attached" });
    await page.waitForTimeout(300);
    await page.evaluate(() => window.scrollTo(0, 400));
    await page.waitForTimeout(350);
    const transform = await page
      .locator('[data-parallax-layer="1"]')
      .evaluate((el) => getComputedStyle(el).transform);
    if (reducedMotion === "reduce") assert.equal(transform, "none");
    else assert.notEqual(transform, "none");
    await page.getByRole("textbox", { name: "Search movies and TV shows" }).fill("Arrival");
    await page.getByRole("button", { name: "Search", exact: true }).click();
    await page.getByRole("button", { name: "Back to featured" }).click();
    await page.locator('[data-parallax-layer="1"]').waitFor({ state: "attached" });
    assert.deepEqual(errors, []);
    await context.close();
  }
  console.log("PASS: parallax on scroll, reduced motion, search/unmount and hero remount");
} finally {
  await browser.close();
}
