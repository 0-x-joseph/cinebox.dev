// Run with the frontend and backend running. Install Playwright externally, then:
// PLAYWRIGHT_MODULE=/path/to/playwright node scripts/movie-details.smoke.mjs
import assert from "node:assert/strict";
const { chromium } = await import(
  process.env.PLAYWRIGHT_MODULE ? `${process.env.PLAYWRIGHT_MODULE}/index.mjs` : "playwright"
);

(async () => {
  const browser = await chromium.launch({
    executablePath:
      process.env.BROWSER_PATH || "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    headless: true,
    args: ["--use-gl=angle", "--use-angle=swiftshader", "--enable-unsafe-swiftshader"],
  });
  try {
    const page = await browser.newPage();
    page.setDefaultTimeout(15000);
    page.setDefaultNavigationTimeout(20000);
    const errors = [];
    page.on("pageerror", (error) => errors.push(error.message));
    const base = process.env.TEST_BASE_URL || "http://localhost:3000";
    await page.goto(`${base}/media/movie/550`);
    await page.getByRole("heading", { name: "Fight Club", exact: true }).waitFor();
    await page.getByText("8.4", { exact: false }).waitFor();
    await page.getByText("David Fincher", { exact: true }).waitFor();
    await page.getByText("139 min", { exact: true }).waitFor();
    await page.getByText("Brad Pitt", { exact: true }).waitFor();
    const trailer = page.getByRole("region", { name: "A first look" }).locator("iframe");
    await trailer.waitFor();
    assert.match(
      await trailer.getAttribute("src"),
      /^https:\/\/www\.youtube-nocookie\.com\/embed\/[A-Za-z0-9_-]{11}\?playsinline=1$/,
    );
    assert.match(await trailer.getAttribute("title"), /Fight Club/);
    assert.notEqual(await trailer.getAttribute("allowfullscreen"), null);
    await page.getByLabel("Country", { exact: true }).selectOption("US");
    assert.match(
      await page.getByRole("link", { name: /View watch options/ }).getAttribute("href"),
      /locale=US$/,
    );
    await page.getByLabel("Country", { exact: true }).selectOption("MA");
    for (const width of [320, 768, 1024, 1440]) {
      await page.setViewportSize({ width, height: 1000 });
      assert(
        await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth),
        `Overflow at ${width}px`,
      );
    }

    if (process.env.CAPTURE_SCREENSHOTS) {
      for (const img of await page.locator("article img").all()) {
        await img.scrollIntoViewIfNeeded();
        await img.evaluate((element) => element.decode().catch(() => {}));
      }
      await page.evaluate(() => window.scrollTo(0, 0));
      await page.screenshot({
        path: "/private/tmp/cinebox-rich-desktop.png",
        fullPage: true,
        timeout: 30000,
      });
    }
    await page.setViewportSize({ width: 390, height: 844 });
    if (process.env.CAPTURE_SCREENSHOTS)
      await page.screenshot({
        path: "/private/tmp/cinebox-rich-mobile.png",
        fullPage: true,
        timeout: 30000,
      });
    const recommendation = page
      .getByRole("region", { name: "Keep exploring" })
      .getByRole("link")
      .first();
    const recommendationUrl = await recommendation.getAttribute("href");
    await recommendation.click();
    await page.waitForURL(`${base}${recommendationUrl}`);
    await page.locator("h1").waitFor();
    await page.goto(`${base}/media/movie/550`);

    const movieRoute = /\/backend\/api\/v1\/media\/movies\/550\/?$/;
    await page.route(movieRoute, (route) =>
      route.fulfill({ status: 503, json: { success: false, message: "Please try again." } }),
    );
    await page.reload();
    await page.locator("section[role=alert]").waitFor();
    await page.unroute(movieRoute);
    await page.getByRole("button", { name: "Try again" }).click();
    await page.getByRole("heading", { name: "Fight Club", exact: true }).waitFor();
    // Keep discovery deterministic; the details request above uses the real backend.
    const movie = {
      tmdb_id: 550,
      media_type: "movie",
      title: "Fight Club",
      poster_path: "/jSziioSwPVrOy9Yow3XhWIBDjq1.jpg",
    };
    await page.route("**/backend/api/v1/media/**", (route) => {
      const path = new URL(route.request().url()).pathname.replace(/\/$/, "");
      if (path.includes("/movies/550")) return route.continue();
      const data = path.endsWith("/genres")
        ? { movies: [], tv: [] }
        : path.endsWith("/trending")
          ? [movie]
          : { results: [movie], page: 1, total_pages: 1 };
      return route.fulfill({ json: { success: true, data } });
    });
    console.log("Checking Discover navigation");
    await page.goto(`${base}/discover`);
    await page.getByRole("link", { name: "View Fight Club details" }).click();
    await page.getByRole("heading", { name: "Fight Club", exact: true }).waitFor();
    console.log("Checking Discover navigation");
    await page.goto(`${base}/discover`);
    const gallery = page.getByRole("region", { name: /Circular image gallery/ });
    await gallery.locator("canvas").waitFor();
    await page.waitForTimeout(1000);
    await gallery.focus();
    console.log("Gallery keyboard");
    await page.keyboard.press("Enter");
    await page.waitForURL("**/media/movie/550");
    console.log("Checking Discover navigation");
    await page.goto(`${base}/discover`);
    await gallery.locator("canvas").waitFor();
    await page.waitForTimeout(1000);
    console.log("Gallery click");
    const box = await gallery.boundingBox();
    await page.mouse.click(box.x + box.width / 2, box.y + box.height / 2);
    await page.waitForURL("**/media/movie/550");
    assert.deepEqual(errors, []);
    console.log(
      "PASS: enriched live details, cast, trailer, regional providers, recommendations, responsive widths, retry, grid link, gallery keyboard and click; no runtime errors.",
    );
  } finally {
    await browser.close();
  }
})().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
