import assert from "node:assert/strict";
import { chromium } from "playwright";
const browser = await chromium.launch();
try {
  for (const width of [390, 1440]) {
    const context = await browser.newContext({
      viewport: { width, height: 900 },
      reducedMotion: width === 390 ? "reduce" : "no-preference",
    });
    const requests = [];
    await context.route("**/backend/api/v1/**", (route) => {
      const url = new URL(route.request().url()),
        path = url.pathname;
      requests.push(url);
      const page = Number(url.searchParams.get("page") || 1);
      const type = path.includes("/tv") ? "tv" : "movie";
      const items = Array.from({ length: 10 }, (_, i) => ({
        id: `${page * 100 + i}_${type}`,
        tmdb_id: page * 100 + i,
        media_type: type,
        title: `${type} page ${page} title ${i}`,
        poster_path: "/test-poster.svg",
        backdrop_path: "/test-poster.svg",
        overview: "A new story.",
        vote_average: 8,
        genres: [],
        release_date: "2026-10-01",
      }));
      const data = path.includes("/users/me")
        ? { id: 42, username: "tester" }
        : path.endsWith("/genres")
          ? { movies: [{ id: 28, name: "Action" }], tv: [{ id: 28, name: "Action" }] }
          : path.includes("/for-you")
            ? {
                results: items.slice(0, 4).map((item) => ({
                  ...item,
                  content_type: type,
                  reason: `Because you liked story ${item.tmdb_id}.`,
                })),
              }
            : /\/media\/(movies|tv)\/\d+$/.test(path)
              ? { ...items[0], id: "100_movie", runtime: 120, adult: false }
              : path.includes("/discover") || path.includes("/search")
                ? { page, total_pages: type === "tv" ? 2 : 3, results: items }
                : path.endsWith("/trending")
                  ? items
                  : [];
      if (path.includes("/discover") || path.includes("/search"))
        return route.fulfill({
          json: {
            success: true,
            data: items,
            meta: {
              pagination: {
                count: 1001,
                next: page < (type === "tv" ? 2 : 3) ? page + 1 : null,
                previous: page > 1 ? page - 1 : null,
              },
            },
          },
        });
      return route.fulfill({ json: { success: true, data } });
    });
    await context.route("**/test-poster.svg", (route) =>
      route.fulfill({
        contentType: "image/svg+xml",
        body: '<svg xmlns="http://www.w3.org/2000/svg" width="400" height="600"><rect width="400" height="600" fill="#32574b"/></svg>',
      }),
    );
    const page = await context.newPage();
    const errors = [];
    page.on("pageerror", (error) => errors.push(error.message));
    await page.goto("http://localhost:3000/home");
    const recommendations = page.getByRole("region", { name: "For You.", exact: true });
    await recommendations.getByRole("heading", { name: "movie page 1 title 0" }).waitFor();
    await recommendations.getByRole("button", { name: "Next recommendation", exact: true }).click();
    await recommendations.getByRole("heading", { name: "movie page 1 title 1" }).waitFor();
    const bottom = page.getByRole("region", { name: "Top Rated", exact: true });
    await bottom.scrollIntoViewIfNeeded();
    assert(await page.evaluate(() => scrollY > 500));
    await bottom.locator('a[href="/media/movie/100"]').click();
    await page.waitForURL("**/media/movie/100");
    await page
      .getByRole("heading", { name: "movie page 1 title 0", exact: true, level: 1 })
      .waitFor();
    await page.waitForTimeout(250);
    assert(await page.evaluate(() => scrollY < 5), "Movie detail must open at top");
    await page.goto("http://localhost:3000/discover");
    const pagination = page.getByRole("navigation", { name: "Discover pagination" });
    await pagination.getByText(/^Page 1(?: of 3)?$/).waitFor();
    await pagination.getByRole("button", { name: "Next", exact: true }).click();
    await pagination.getByText(/^Page 2(?: of 3)?$/).waitFor();
    assert(
      requests.some(
        (url) => url.pathname.endsWith("/discover/movies") && url.searchParams.get("page") === "2",
      ),
    );
    assert(
      requests.some(
        (url) => url.pathname.endsWith("/discover/tv") && url.searchParams.get("page") === "2",
      ),
    );
    await pagination.getByRole("button", { name: "Next", exact: true }).click();
    await pagination.getByText("Page 3 of 3", { exact: true }).waitFor();
    assert(await pagination.getByRole("button", { name: "Next", exact: true }).isDisabled());
    assert(
      !requests.some(
        (url) => url.pathname.endsWith("/discover/tv") && url.searchParams.get("page") === "3",
      ),
    );
    await page
      .getByRole("group", { name: "Media type" })
      .getByRole("button", { name: "Movies", exact: true })
      .click();
    await pagination.getByText(/^Page 1(?: of 3)?$/).waitFor();
    await page.getByRole("button", { name: "Open genres", exact: true }).click();
    await page
      .locator("#discover-genre-panel")
      .getByRole("button", { name: /Action/ })
      .click();
    await pagination.getByText(/^Page 1(?: of 3)?$/).waitFor();
    await pagination.getByRole("button", { name: "Next", exact: true }).click();
    await pagination.getByText(/^Page 2(?: of 3)?$/).waitFor();
    assert(
      requests.some(
        (url) =>
          url.pathname.endsWith("/discover/movies") &&
          url.searchParams.get("page") === "2" &&
          url.searchParams.get("with_genres") === "28",
      ),
    );
    await page.goto("http://localhost:3000/discover?q=Arrival");
    await pagination.getByText(/^Page 1(?: of 3)?$/).waitFor();
    await pagination.getByRole("button", { name: "Next", exact: true }).click();
    await pagination.getByText(/^Page 2(?: of 3)?$/).waitFor();
    assert(
      requests.some(
        (url) => url.pathname.endsWith("/search/Arrival") && url.searchParams.get("page") === "2",
      ),
    );
    assert.deepEqual(errors, []);
    await context.close();
  }
  console.log(
    "PASS: connected recommendations, detail scroll reset, backend pagination, unequal totals, filter reset, search pagination at mobile and desktop widths",
  );
} finally {
  await browser.close();
}
