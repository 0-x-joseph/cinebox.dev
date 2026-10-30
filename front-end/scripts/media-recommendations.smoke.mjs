import assert from "node:assert/strict";
import { chromium } from "playwright";

const base = process.env.TEST_BASE_URL || "http://127.0.0.1:3001";
const browser = await chromium.launch();
try {
  const page = await browser.newPage();
  await page.context().addCookies([{ name: "csrftoken", value: "test", url: base }]);
  let castFailed = true;
  const requests = [];
  await page.route("**/backend/api/v1/**", async (route) => {
    const request = route.request();
    const method = request.url().match(/recommend\/by-(description|cast|covers)\//)?.[1];
    if (method) {
      assert.equal(request.method(), "POST");
      const item = { tmdb_id: 550, content_type: "movie" };
      assert.deepEqual(request.postDataJSON(), method === "covers" ? { items: [item] } : item);
      requests.push(method);
      if (method === "cast" && castFailed) return route.fulfill({ status: 503, json: {} });
      return route.fulfill({
        json: {
          data: {
            results:
              method === "covers"
                ? []
                : [
                    {
                      tmdb_id: 42,
                      content_type: "tv",
                      title: `${method} result`,
                      poster_path: null,
                    },
                  ],
          },
        },
      });
    }
    if (request.url().includes("/media/movies/550"))
      return route.fulfill({
        json: {
          success: true,
          data: {
            id: 550,
            tmdb_id: 550,
            media_type: "movie",
            title: "Test movie",
            overview: "Test story",
            poster_path: null,
            backdrop_path: null,
            release_date: null,
            genres: [],
            vote_average: 0,
            adult: false,
            extras_available: false,
          },
        },
      });
    return route.fulfill({ json: { success: true, data: [] } });
  });
  await page.goto(`${base}/media/movie/550`);
  const section = page.getByRole("region", { name: "Keep exploring" });
  await section.getByRole("link", { name: "View description result details" }).waitFor();
  assert.equal(await section.getByRole("link").getAttribute("href"), "/media/tv/42");
  await section.getByRole("button", { name: "By cast & crew" }).click();
  await section.getByRole("button", { name: "Try again" }).waitFor();
  castFailed = false;
  await section.getByRole("button", { name: "Try again" }).click();
  await section.getByRole("link", { name: "View cast result details" }).waitFor();
  await section.getByRole("button", { name: "By cover art" }).click();
  await section.getByText("No similar titles found. Try another option.").waitFor();
  assert.equal(await section.getByRole("link").count(), 0);
  assert.deepEqual(requests, ["description", "cast", "cast", "covers"]);
  await page.setViewportSize({ width: 320, height: 900 });
  assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
  console.log(
    "PASS: three POST endpoints, request bodies, switching cards, links, retry, empty state, mobile width",
  );
} finally {
  await browser.close();
}
