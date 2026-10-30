import assert from "node:assert/strict";
import { chromium } from "playwright";
const browser = await chromium.launch();
try {
  const context = await browser.newContext();
  await context.addCookies([
    { name: "csrftoken", value: "rating-test", domain: "localhost", path: "/" },
  ]);
  let rate = null,
    failSave = false;
  const writes = [];
  await context.route("**/backend/api/v1/**", (route) => {
    const request = route.request(),
      path = new URL(request.url()).pathname;
    if (path.includes("/my-rate/"))
      return route.fulfill({
        status: rate === null ? 404 : 200,
        json: rate === null ? {} : { rate },
      });
    if (path.endsWith("/rate/")) {
      writes.push({
        path,
        method: request.method(),
        body: request.postDataJSON(),
        csrf: request.headers()["x-csrftoken"],
      });
      if (failSave) return route.fulfill({ status: 500, json: {} });
      rate = request.postDataJSON().rate;
      return route.fulfill({ json: { rate } });
    }
    const data = path.includes("/users/me")
      ? { id: 42, username: "tester" }
      : /\/media\/(movies|tv)\/\d+$/.test(path)
        ? {
            id: 123,
            tmdb_id: 100,
            media_type: path.includes("/tv/") ? "tv" : "movie",
            title: "Rating test",
            poster_path: null,
            backdrop_path: null,
            overview: "Test story",
            vote_average: 8,
            genres: [{ id: 18, name: "Drama" }, { id: 18, name: "Drama" }, "Mystery", null],
            adult: false,
          }
        : path.includes("/state")
          ? { user_reaction: null }
          : path.includes("/toggle")
            ? { in_watchlist: false }
            : [];
    return route.fulfill({ json: { success: true, data } });
  });
  const page = await context.newPage();
  const errors = [];
  page.on("pageerror", (error) => errors.push(error.message));
  page.on("console", (message) => {
    if (message.type() === "error" && message.text().includes("same key"))
      errors.push(message.text());
  });
  await page.goto("http://localhost:3000/media/movie/100");
  await page.getByRole("list", { name: "Genres" }).waitFor();
  assert.deepEqual(
    await page.getByRole("list", { name: "Genres" }).getByRole("listitem").allTextContents(),
    ["Drama", "Mystery"],
  );
  const rating = page.getByRole("region", { name: "Your rating", exact: true });
  await rating.getByText("You haven’t rated this title yet.").waitFor();
  await rating.getByRole("radio", { name: "4 stars", exact: true }).check();
  await rating.getByRole("button", { name: "Save rating", exact: true }).click();
  await rating.getByText("Your rating was saved.").waitFor();
  assert.deepEqual(writes[0], {
    path: "/backend/api/v1/preferences/media/123/rate/",
    method: "POST",
    body: { rate: 4 },
    csrf: "rating-test",
  });
  await page.reload();
  await rating.getByRole("button", { name: "Update rating", exact: true }).waitFor();
  assert(await rating.getByRole("radio", { name: "4 stars", exact: true }).isChecked());
  failSave = true;
  await rating.getByRole("radio", { name: "3 stars", exact: true }).check();
  await rating.getByRole("button", { name: "Update rating" }).click();
  await rating.getByRole("alert").waitFor();
  assert.equal(rate, 4);
  failSave = false;
  await rating.getByRole("button", { name: "Update rating" }).click();
  await rating.getByText("Your rating was saved.").waitFor();
  assert.equal(rate, 3);
  await page.goto("http://localhost:3000/media/tv/100");
  await rating.getByRole("button", { name: "Update rating" }).waitFor();
  assert(await rating.getByRole("radio", { name: "3 stars", exact: true }).isChecked());
  assert.deepEqual(errors, []);
  await context.close();
  console.log(
    "PASS: unrated state, authenticated create/update, CSRF, reload persistence, failed-save retry, movie and TV detail integration",
  );
} finally {
  await browser.close();
}
