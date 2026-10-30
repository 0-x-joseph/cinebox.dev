import assert from "node:assert/strict";
import { chromium } from "playwright";
const browser = await chromium.launch({ headless: true });
try {
  for (const width of [390, 1440]) {
    const context = await browser.newContext({ viewport: { width, height: 900 } });
    const lists = Array.from({ length: 12 }, (_, index) => ({
      id: index + 1,
      name: `Collection ${index + 1}`,
      description: "Films for another movie night.",
      visibility: "public",
      owner_username: "tester",
      item_count: index === 11 ? 0 : 3,
      is_default: false,
    }));
    await context.route("**/backend/api/v1/**", (route) => {
      const path = new URL(route.request().url()).pathname.replace(/\/$/, "");
      const match = path.match(/\/watchlist\/(\d+)$/);
      const data = path.includes("/users/me")
        ? { id: 42, username: "tester" }
        : match
          ? {
              ...lists[Number(match[1]) - 1],
              items:
                Number(match[1]) === 12
                  ? []
                  : [1, 2, 3].map((id) => ({
                      id,
                      media: `${id}_movie`,
                      media_title: `Film ${id}`,
                      media_poster: "/artwork-test.svg",
                      status: "completed",
                    })),
            }
          : path.includes("/watchlist/user/") || path.includes("/watchlist/mine")
            ? { results: lists, next: null, count: 12 }
            : path.includes("/watchlist/public") || path.includes("/watchlist/trending")
              ? lists
              : [];
      return route.fulfill({ json: { success: true, data } });
    });
    await context.route("**/artwork-test.svg", (route) =>
      route.fulfill({
        contentType: "image/svg+xml",
        body: '<svg xmlns="http://www.w3.org/2000/svg" width="300" height="450"><rect width="300" height="450" fill="#527766"/></svg>',
      }),
    );
    const page = await context.newPage();
    await page.goto("http://localhost:3000/watchlists");
    for (const tab of ["My watchlists", "Community", "Trending this week"]) {
      await page.getByRole("button", { name: tab, exact: true }).click();
      const card = page.locator('main a[href="/watchlists/1"]');
      await card.getByRole("img", { name: "Film 1", exact: true }).waitFor();
      assert.equal(await card.getByRole("img").count(), 3);
      assert(await card.innerText().then((text) => text.includes("3 titles")));
    }
    await page.mouse.move(width / 2, 600);
    for (let i = 0; i < 18; i++) {
      await page.mouse.wheel(0, 850);
      await page.waitForTimeout(80);
    }
    assert(
      await page.evaluate(
        () => window.scrollY + window.innerHeight >= document.documentElement.scrollHeight - 5,
      ),
    );
    assert(await page.getByText("Your next story starts here", { exact: true }).isVisible());
    assert(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth));
    await context.close();
  }
  console.log("Watchlist previews, tabs, native bottom scrolling and responsive layout passed.");
} finally {
  await browser.close();
}
