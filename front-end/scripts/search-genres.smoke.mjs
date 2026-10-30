import assert from "node:assert/strict";
import { chromium } from "playwright";
const browser = await chromium.launch({ headless: true });
try {
  const page = await browser.newPage({ reducedMotion: "reduce" });
  await page.route("**/backend/api/v1/**", (route) => {
    const url = new URL(route.request().url()),
      path = url.pathname;
    const items = [1, 2].map((id) => ({
      tmdb_id: id,
      media_type: "movie",
      title: `Result ${id}`,
      poster_path: "/test-poster.svg",
    }));
    let data = [];
    if (path.includes("/users/me")) data = { id: 42, username: "tester" };
    if (path.endsWith("/genres"))
      data = {
        movies: [
          { id: 28, name: "Action" },
          { id: 18, name: "Drama" },
        ],
        tv: [],
      };
    if (path.includes("/search/")) data = { page: 1, total_pages: 2, results: items };
    if (/\/movies\/[12]$/.test(path)) {
      const id = Number(path.split("/").pop());
      data = {
        ...items[id - 1],
        id: `${id}_movie`,
        genres: [{ id: id === 1 ? 28 : 18, name: id === 1 ? "Action" : "Drama" }],
        backdrop_path: null,
        cast: [],
      };
    }
    return route.fulfill({ json: { success: true, data } });
  });
  await page.route("**/test-poster.svg", (route) =>
    route.fulfill({
      contentType: "image/svg+xml",
      body: '<svg xmlns="http://www.w3.org/2000/svg" width="400" height="600"><rect width="400" height="600" fill="#245b42"/></svg>',
    }),
  );
  await page.goto("http://localhost:3000/discover?q=test");
  await page.getByRole("button", { name: "Open genres", exact: true }).click();
  await page
    .locator("#discover-genre-panel")
    .getByRole("button", { name: /Action/ })
    .click();
  await page.waitForFunction(
    () => document.querySelectorAll(".media-masonry__poster").length === 1,
  );
  assert.equal(await page.locator(".media-masonry__poster").getAttribute("href"), "/media/movie/1");
  await page.getByRole("button", { name: "Clear genre filter" }).click();
  await page.waitForFunction(
    () => document.querySelectorAll(".media-masonry__poster").length === 2,
  );
  for (const width of [320, 390, 1440]) {
    await page.setViewportSize({ width, height: 900 });
    assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
  }
  console.log(
    "PASS: genre menu visible during search, genre filtering uses details, clear restores results, responsive widths",
  );
} finally {
  await browser.close();
}
