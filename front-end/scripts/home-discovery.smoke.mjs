import assert from "node:assert/strict";
import { chromium } from "playwright";

const browser = await chromium.launch({ headless: true });
try {
  for (const width of [390, 1440]) {
    const context = await browser.newContext({
      viewport: { width, height: 900 },
      reducedMotion: width === 390 ? "reduce" : "no-preference",
    });
    const requests = [];
    let failTv = true;
    await context.route("**/backend/api/v1/**", (route) => {
      const url = new URL(route.request().url());
      requests.push(url);
      if (url.pathname.includes("/discover/tv") && failTv)
        return route.fulfill({ status: 503, json: { success: false } });
      const items = Array.from({ length: 12 }, (_, i) => ({
        tmdb_id: i + 1,
        media_type: url.pathname.includes("/tv") ? "tv" : "movie",
        title: `Test title ${i + 1}`,
        poster_path: i === 11 ? null : i === 10 ? "/broken-poster.svg" : "/test-poster.svg",
        backdrop_path: "/test-poster.svg",
        vote_average: 8.5,
        overview: "A story worth watching.",
        release_date: "2026-10-01",
      }));
      const data = url.pathname.includes("/users/me")
        ? { id: 42, username: "tester" }
        : url.pathname.includes("/watchlist/public")
          ? [
              {
                id: 7,
                name: "Weekend favorites",
                description: "*[Demo: launch-demo] Stories I keep coming back to.&#x20;*",
                owner_username: "tester",
                visibility: "public",
                item_count: 4,
              },
            ]
          : url.pathname.endsWith("/watchlist/7")
            ? {
                id: 7,
                items: [1, 2, 3].map((id) => ({
                  id,
                  media: `${id}_movie`,
                  media_title: `Collection title ${id}`,
                  media_poster: "/test-poster.svg",
                  status: "completed",
                })),
              }
            : url.pathname.includes("/for-you")
              ? { results: [] }
              : url.pathname.includes("/media/")
                ? { results: items }
                : [];
      return route.fulfill({ json: { success: true, data } });
    });
    await context.route("**/broken-poster.svg", (route) =>
      route.fulfill({ status: 404, body: "" }),
    );
    await context.route("**/test-poster.svg", (route) =>
      route.fulfill({
        contentType: "image/svg+xml",
        body: '<svg xmlns="http://www.w3.org/2000/svg" width="400" height="600"><rect width="400" height="600" fill="#32574b"/></svg>',
      }),
    );
    const page = await context.newPage();
    const errors = [];
    page.on("pageerror", (error) => errors.push(error.message));
    await page.goto(process.env.TEST_BASE_URL || "http://localhost:3000/home");
    for (const title of [
      "Trending",
      "Now Playing",
      "Coming Soon",
      "Community Collections",
      "On the Air",
      "Top Rated",
    ])
      await page
        .getByRole("heading", {
          name: title === "Community Collections" || title === "Trending" ? title : `${title}.`,
          exact: true,
        })
        .waitFor();
    const upcoming = page.getByRole("region", { name: "Coming Soon", exact: true });
    await upcoming.getByRole("button", { name: "Next upcoming movies" }).click();
    assert(
      requests.some(
        (url) =>
          url.pathname.endsWith("/discover/movies") &&
          url.searchParams.has("primary_release_date.gte") &&
          url.searchParams.get("sort_by") === "primary_release_date.asc",
      ),
    );
    const playing = page.getByRole("region", { name: "Now Playing", exact: true });
    await playing.locator(".fan-card").first().waitFor();
    await playing.getByRole("button", { name: "Today", exact: true }).click();
    await playing.locator(".fan-card").first().waitFor();
    assert(
      requests.some(
        (url) =>
          url.searchParams.get("with_release_type") === "2|3" &&
          url.searchParams.get("release_date.gte") === url.searchParams.get("release_date.lte"),
      ),
    );
    await playing.getByRole("button", { name: "This Week", exact: true }).click();
    await playing.locator(".fan-card").first().waitFor();
    await page.waitForTimeout(width === 390 ? 100 : 1800);
    await playing.getByRole("button", { name: "Next", exact: true }).click();
    assert.equal(await playing.locator(".fan-card").count(), 10);
    const trending = page.getByRole("region", { name: "Trending", exact: true });
    await trending.getByRole("button", { name: "Today", exact: true }).click();
    await trending.getByRole("link", { name: "1. Test title 1", exact: true }).waitFor();
    assert(
      requests.some(
        (url) =>
          url.pathname.endsWith("/trending") && url.searchParams.get("time_window") === "day",
      ),
    );
    await trending.getByRole("button", { name: "This Week", exact: true }).click();
    await trending.getByRole("link", { name: "1. Test title 1", exact: true }).waitFor();
    assert(
      requests.some(
        (url) =>
          url.pathname.endsWith("/trending") && url.searchParams.get("time_window") === "week",
      ),
    );
    await trending.getByRole("button", { name: "Next Trending", exact: true }).click();
    assert.equal(
      await page.locator('main a[href="/media/movie/11"], main a[href="/media/movie/12"]').count(),
      0,
    );
    const tv = page.getByRole("region", { name: "On the Air", exact: true });
    await tv.getByText("We couldn’t load on the air.").waitFor();
    failTv = false;
    await tv.getByRole("button", { name: "Try again" }).click();
    await tv.locator('a[href="/media/tv/1"]').waitFor();
    await tv
      .getByRole("button", { name: "Look through window: Test title 1", exact: true })
      .click();
    await tv.getByRole("region", { name: "Test title 1 preview", exact: true }).waitFor();
    await page.keyboard.press("Escape");
    assert.equal(
      await tv.getByRole("region", { name: "Test title 1 preview", exact: true }).count(),
      0,
    );
    await tv.getByRole("button", { name: "Next TV windows", exact: true }).click();
    await tv
      .getByRole("button", { name: "Look through window: Test title 3", exact: true })
      .waitFor();
    assert.equal(
      await page
        .getByRole("link", { name: "Read more: Weekend favorites", exact: true })
        .getAttribute("href"),
      "/watchlists/7",
    );
    const community = page.getByRole("region", { name: "Community Collections", exact: true });
    assert.equal(await community.getByRole("img", { name: /Collection title/ }).count(), 3);
    assert.equal(
      await community.getByRole("link", { name: /@tester/ }).getAttribute("href"),
      "/users/tester",
    );
    await community.getByText("4 titles", { exact: true }).waitFor();
    await community.getByText("Stories I keep coming back to.", { exact: true }).waitFor();
    assert(!(await community.innerText()).includes("[Demo:"));
    assert(!(await community.innerText()).includes("&#x20;"));
    assert(
      requests.some(
        (url) =>
          url.searchParams.get("with_release_type") === "2|3" &&
          url.searchParams.has("release_date.gte"),
      ),
    );
    assert(
      requests.some(
        (url) => url.searchParams.has("air_date.gte") && url.searchParams.has("air_date.lte"),
      ),
    );
    assert(
      requests.some(
        (url) =>
          url.searchParams.get("sort_by") === "vote_average.desc" &&
          url.searchParams.get("vote_count.gte") === "300",
      ),
    );
    assert(await page.locator("main").evaluate((el) => el.scrollWidth <= window.innerWidth));

    await page.mouse.move(width / 2, 600);
    for (let i = 0; i < 24; i++) {
      await page.mouse.wheel(0, 900);
      await page.waitForTimeout(60);
    }
    assert(
      await page.evaluate(
        () => window.scrollY + window.innerHeight >= document.documentElement.scrollHeight - 5,
      ),
      "Wheel scrolling reaches the home page bottom",
    );
    assert.deepEqual(errors, []);
    await context.close();
  }
  console.log(
    "PASS: home feeds, filters, TV retry, carousel navigation, collection links, mobile overflow, reduced motion",
  );
} finally {
  await browser.close();
}
