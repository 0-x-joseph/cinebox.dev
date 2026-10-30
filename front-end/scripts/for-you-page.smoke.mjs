import assert from "node:assert/strict";
import { chromium } from "playwright";
const browser = await chromium.launch({ headless: true });
const base = process.env.TEST_BASE_URL || "http://localhost:3000";
try {
  const page = await browser.newPage({ reducedMotion: "reduce" });
  let mode = "success",
    saved = false,
    failSave = true,
    signedIn = true;
  const offsets = [];
  const list = { id: 7, name: "Weekend picks", visibility: "private", owner_username: "tester" };
  await page.context().addCookies([{ name: "csrftoken", value: "test-csrf", url: base }]);
  await page.route("**/backend/api/v1/**", (route) => {
    const url = new URL(route.request().url()),
      path = url.pathname;
    if (path.includes("users/me"))
      return route.fulfill({
        status: signedIn ? 200 : 401,
        json: { data: { id: 42, username: "tester" } },
      });
    if (path.includes("auth/token/refresh")) return route.fulfill({ status: 401, json: {} });
    if (path.endsWith("/watchlist/mine")) return route.fulfill({ json: { data: [list] } });
    if (path.endsWith("/watchlist/7"))
      return route.fulfill({
        json: {
          data: {
            ...list,
            items: saved
              ? [{ id: 1, media: "1_movie", media_title: "Pick 1", status: "plan_to_watch" }]
              : [],
          },
        },
      });
    if (path.endsWith("/watchlist/7/items/add")) {
      assert.deepEqual(route.request().postDataJSON(), { media_id: "1_movie" });
      if (failSave) return route.fulfill({ status: 503, json: {} });
      saved = true;
      return route.fulfill({ json: { success: true, data: {} } });
    }
    if (path.includes("recommend/for-you")) {
      assert.equal(url.searchParams.get("limit"), "24");
      const offset = Number(url.searchParams.get("offset"));
      offsets.push(offset);
      if (mode === "error" || (mode === "next-error" && offset > 0))
        return route.fulfill({ status: 503, json: {} });
      return route.fulfill({
        json: {
          source: "content-based",
          results:
            mode === "empty"
              ? []
              : Array.from({ length: offset ? 2 : 24 }, (_, i) => ({
                  tmdb_id: offset + i + 1,
                  title: `Pick ${offset + i + 1}`,
                  content_type: i % 2 ? "tv" : "movie",
                  poster_path: "/poster.jpg",
                  score: 0.9 - i / 100,
                  reason:
                    i === 2
                      ? "A longer real recommendation reason that stays visible alongside the poster without losing its final words."
                      : "Because you liked a related title.",
                  match_type: i % 2 ? "popularity" : "similarity",
                })),
        },
      });
    }
    if (path.includes("/media/movies/") || path.includes("/media/tv/")) {
      const id = Number(path.split("/").pop()),
        type = path.includes("/tv/") ? "tv" : "movie";
      return route.fulfill({
        json: {
          success: true,
          data: {
            id: `${id}_${type}`,
            tmdb_id: id,
            title: `Pick ${id}`,
            overview:
              id === 2
                ? "An unexpected journey brings two strangers together. ".repeat(40)
                : "An unexpected journey brings two strangers together.",
            backdrop_path: "/backdrop.jpg",
            poster_path: "/poster.jpg",
            genres: ["Science Fiction", "Drama"],
            release_date: "2024-01-01",
            vote_average: 8.2,
            runtime: 125,
          },
        },
      });
    }
    return route.fulfill({ json: { success: true, data: [] } });
  });
  await page.route("**/media-image/**", (route) =>
    route.fulfill({
      contentType: "image/svg+xml",
      body: '<svg xmlns="http://www.w3.org/2000/svg" width="600" height="900"><rect width="600" height="900" fill="#29434c"/></svg>',
    }),
  );
  await page.goto(`${base}/foryou`);
  await page.getByRole("heading", { name: "Pick 1", exact: true }).first().waitFor();
  assert.equal(await page.locator("article").count(), 24);
  await page.getByRole("button", { name: "Next spotlight", exact: true }).click();
  await page
    .getByRole("region", { name: "Featured recommendation" })
    .getByRole("heading", { name: "Pick 2", exact: true })
    .waitFor();
  await page.getByRole("button", { name: "Previous spotlight", exact: true }).click();
  await page.getByText("Score 0.900", { exact: true }).waitFor();
  assert.equal(await page.locator('a[href="/profile/analytics"]').count(), 2);
  const previous = page.getByRole("button", { name: "Previous", exact: true });
  assert(await previous.isDisabled());
  await page.getByRole("button", { name: "Discovery", exact: true }).click();
  assert.equal(await page.locator("article").count(), 12);
  await page
    .getByRole("group", { name: "Format", exact: true })
    .getByRole("button", { name: "Films", exact: true })
    .click();
  await page.getByText("No picks match these filters on this page.").waitFor();
  await page.getByRole("button", { name: "Clear filters" }).click();
  assert.equal(await page.locator("article").count(), 24);
  await page
    .getByRole("region", { name: "Featured recommendation" })
    .getByRole("button", { name: "Manage watchlists for Pick 1" })
    .click();
  const dialog = page.getByRole("dialog", { name: "Save to a watchlist" });
  await dialog.getByRole("button", { name: /Weekend picks/ }).click();
  await dialog.getByRole("button", { name: "Refresh lists" }).waitFor();
  failSave = false;
  await dialog.getByRole("button", { name: "Refresh lists" }).click();
  await dialog.getByRole("button", { name: /Weekend picks/ }).click();
  await page.waitForFunction(() => document.querySelector('dialog button[aria-pressed="true"]'));
  assert(saved);
  await dialog.getByRole("button", { name: "Done", exact: true }).click();
  for (const width of [320, 390, 768, 1440]) {
    await page.setViewportSize({ width, height: 1000 });
    assert(
      await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth),
      `Overflow at ${width}px`,
    );
    const hero = page.getByRole("region", { name: "Featured recommendation" });
    const before = await hero.boundingBox();
    const actionBefore = await hero
      .getByRole("link", { name: "View details", exact: true })
      .boundingBox();
    await page.getByRole("button", { name: "Next spotlight", exact: true }).click();
    await hero.getByRole("heading", { name: "Pick 2", exact: true }).waitFor();
    await page.waitForFunction(
      () => document.querySelector('[aria-label="Synopsis"]')?.textContent.length > 500,
    );
    const after = await hero.boundingBox();
    const actionAfter = await hero
      .getByRole("link", { name: "View details", exact: true })
      .boundingBox();
    assert(Math.abs(before.height - after.height) < 1, `Spotlight height changed at ${width}`);
    assert(
      Math.abs(actionBefore.y - before.y - (actionAfter.y - after.y)) < 1,
      `Actions shifted at ${width}`,
    );
    const poster = await hero.locator(":scope > div").nth(2).boundingBox();
    const content = await hero.locator(":scope > div").nth(3).boundingBox();
    assert(
      width <= 700
        ? poster.y + poster.height <= content.y + 1
        : poster.x + poster.width <= content.x + 1,
      `Poster overlaps content at ${width}`,
    );
    await page.getByRole("button", { name: "Previous spotlight", exact: true }).click();
  }
  await page.evaluate(() => window.scrollTo(0, 0));
  await page.screenshot({ path: "/tmp/foryou-spotlight.png" });
  await page.screenshot({ path: "/tmp/foryou-page.png", fullPage: true });
  const heights = await page
    .locator("article")
    .evaluateAll((cards) => cards.map((card) => card.getBoundingClientRect().height));
  assert(
    heights.every((height) => height > 0),
    "All recommendation cards render",
  );
  mode = "next-error";
  await page.getByRole("button", { name: "Next picks" }).click();
  await page.getByRole("button", { name: "Try again" }).waitFor();
  assert.equal(
    await page.locator("article").count(),
    24,
    "Failed navigation preserves the current page",
  );
  mode = "success";
  await page.getByRole("button", { name: "Try again" }).click();
  await page.getByRole("heading", { name: "Pick 25", exact: true }).first().waitFor();
  assert(await page.getByRole("button", { name: "Next picks" }).isDisabled());
  await previous.click();
  await page.getByRole("heading", { name: "Pick 1", exact: true }).first().waitFor();
  assert.deepEqual(offsets, [0, 24, 24, 0]);
  mode = "empty";
  await page.getByRole("button", { name: "Refresh", exact: true }).click();
  await page.getByText("Your next discovery is still out there.").waitFor();
  signedIn = false;
  await page.goto(`${base}/foryou`);
  await page.waitForURL("**/login?next=%2Fforyou");
  console.log(
    "PASS: source/format filters, 24-pick grid, spotlight controls and scores, responsive widths, offset Previous/Next, preserved-page retry, watchlist recovery, taste links, empty state, and auth redirect",
  );
} finally {
  await browser.close();
}
