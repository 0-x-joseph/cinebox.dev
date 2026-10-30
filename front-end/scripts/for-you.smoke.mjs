import assert from "node:assert/strict";
import { chromium } from "playwright";
const browser = await chromium.launch();
try {
  const page = await browser.newPage({ reducedMotion: "reduce" });
  let mode = "error",
    requests = 0;
  await page.route("**/backend/api/v1/**", (route) => {
    const url = route.request().url();
    if (url.includes("recommend/for-you/")) {
      requests++;
      assert.equal(route.request().method(), "GET");
      if (mode === "error") return route.fulfill({ status: 503, json: {} });
      return route.fulfill({
        json: {
          results:
            mode === "empty"
              ? []
              : Array.from({ length: 5 }, (_, i) => ({
                  tmdb_id: i + 1,
                  content_type: i === 1 ? "tv" : "movie",
                  title: `Pick ${i + 1}`,
                  poster_path: "/poster.jpg",
                  score: 0.8,
                  reason: "Inspired by your recent watches.",
                })),
          source: "hybrid",
        },
      });
    }
    if (url.includes("users/me"))
      return route.fulfill({ json: { data: { id: 42, username: "tester" } } });
    return route.fulfill({ json: { success: true, data: [] } });
  });
  await page.route("**/media-image/**", (route) =>
    route.fulfill({
      contentType: "image/svg+xml",
      body: '<svg xmlns="http://www.w3.org/2000/svg" width="300" height="450"><rect width="300" height="450" fill="#264f43"/></svg>',
    }),
  );
  await page.goto(process.env.TEST_BASE_URL || "http://localhost:3000/home");
  const section = page.getByRole("region", { name: "For You." });
  await section.getByRole("button", { name: "Try again" }).waitFor();
  mode = "success";
  await section.getByRole("button", { name: "Try again" }).click();
  await section.getByRole("heading", { name: "Pick 1", exact: true }).waitFor();
  await section.getByRole("button", { name: "Next recommendation" }).click();
  assert.equal(
    await section.getByRole("link", { name: "Explore series" }).getAttribute("href"),
    "/media/tv/2",
  );
  for (const width of [320, 390, 1440]) {
    await page.setViewportSize({ width, height: 900 });
    assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
  }
  await section.scrollIntoViewIfNeeded();
  await page.screenshot({ path: "/tmp/for-you.png" });
  const beforeStorage = requests;
  await page.evaluate(() =>
    window.dispatchEvent(
      new StorageEvent("storage", { key: "cinebox:chat:v1:42", newValue: "[]" }),
    ),
  );
  await page.waitForTimeout(150);
  assert.equal(requests, beforeStorage, "Unrelated storage must not restart recommendations");
  mode = "empty";
  await page.evaluate(() => window.dispatchEvent(new Event("auth-session-changed")));
  await section.getByText("Your next favorite is out there.").waitFor();
  assert(requests >= 3);
  console.log("PASS: authenticated GET, retry, carousel links, responsive layout, and empty state");
} finally {
  await browser.close();
}
