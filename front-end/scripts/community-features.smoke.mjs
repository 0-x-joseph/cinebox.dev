import assert from "node:assert/strict";
import { chromium } from "playwright";
const browser = await chromium.launch();
const base = process.env.TEST_BASE_URL || "http://localhost:3000";
try {
  const context = await browser.newContext({ reducedMotion: "reduce" });
  await context.addCookies([{ name: "csrftoken", value: "community-test", url: base }]);
  const me = {
    id: "a",
    username: "alex",
    display_name: "Alex",
    email: "alex@example.com",
    timezone: "UTC",
    language: "en",
    bio: "",
    avatar: null,
    created_at: "2026-01-01",
    is_private: false,
  };
  const peer = { ...me, id: "b", username: "bob", display_name: "Bob" };
  const media = {
    id: "100_movie",
    tmdb_id: 100,
    media_type: "movie",
    title: "Arrival",
    overview: "A story",
    poster_path: null,
    backdrop_path: null,
    vote_average: 8,
    genres: [],
  };
  let ratings = [{ id: 1, media: media.id, media_title: media.title, rate: 4 }],
    blocked = false,
    failBulk = true,
    failPassword = true;
  const writes = [],
    errors = [];
  await context.route("**/backend/api/v1/**", (route) => {
    const req = route.request(),
      url = new URL(req.url()),
      path = url.pathname.replace(/\/$/, "");
    const send = (data, status = 200) =>
      route.fulfill({ status, json: { success: status < 400, data } });
    if (!["GET", "HEAD"].includes(req.method())) {
      assert.equal(req.headers()["x-csrftoken"], "community-test");
      writes.push({ path, method: req.method(), body: req.postData() ? req.postDataJSON() : null });
    }
    if (path.endsWith("/users/me")) return send(me);
    if (path.endsWith("/users/bob")) return send(peer);
    if (path.endsWith("/mfa/status")) return send({ mfa_enabled: false });
    if (path.endsWith("/auth/passkeys")) return send([]);
    if (path.endsWith("/password/change")) {
      if (failPassword)
        return route.fulfill({
          status: 400,
          json: { success: false, errors: { old_password: ["Incorrect current password."] } },
        });
      return send({ detail: "Password changed." });
    }
    if (path.endsWith("/blocks/b/status"))
      return send({
        user_id: "b",
        has_blocked: blocked,
        is_blocked: blocked,
        is_blocked_by: false,
      });
    if (path.endsWith("/blocks/list"))
      return send(
        blocked ? [{ user_id: "b", username: "bob", reason: "", created_at: "2026-01-01" }] : [],
      );
    if (path.endsWith("/blocks") && req.method() === "POST") {
      blocked = true;
      return send({});
    }
    if (path.endsWith("/blocks/b") && req.method() === "DELETE") {
      blocked = false;
      return route.fulfill({ status: 204 });
    }
    if (path.includes("/social/followers")) return send({ followers: 0 });
    if (path.includes("/social/following/") && path.endsWith("/count"))
      return send({ following: 0 });
    if (path.includes("/social/followings/")) return send({ results: [], count: 0, next: null });
    if (path.endsWith("/ratings/me")) return send(ratings);
    if (path.endsWith("/ratings/summary"))
      return send({ total_rated: ratings.length, average_given: ratings.length ? 4 : null });
    if (path.endsWith("/ratings/bulk")) {
      if (failBulk) return send({}, 500);
      ratings = req.postDataJSON().items.map((item, index) => ({
        id: index + 1,
        media: item.media,
        media_title: item.media === "100_movie" ? "Arrival" : "Dune",
        rate: item.rate,
      }));
      return send(ratings);
    }
    if (path.endsWith("/rate/delete")) {
      ratings = ratings.filter((item) => !path.includes(`/${item.media}/`));
      return route.fulfill({ status: 204 });
    }
    if (path.endsWith("/my-rate")) return ratings.length ? send(ratings[0]) : send({}, 404);
    if (path.endsWith("/stats") && path.includes("/preferences/"))
      return send({
        average: ratings.length ? 4 : null,
        count: ratings.length,
        distribution: ratings.length ? { "4.0": ratings.length } : {},
      });
    if (path.endsWith("/top-rated"))
      return send([{ id: "100_movie", title: "Arrival", avg_rate: 4, votes: 5 }]);
    if (path.endsWith("/posts/me")) {
      const post = {
        id: 1,
        media: "100_movie",
        title: "My first review",
        body: "A thoughtful film.",
        score: 2,
        replies_count: 1,
        parent: null,
        is_deleted: false,
        created_at: "2026-01-01T10:00:00Z",
      };
      return route.fulfill({
        json: {
          success: true,
          data:
            url.searchParams.get("offset") === "20"
              ? [{ ...post, id: 21, title: "Older review" }]
              : Array.from({ length: 20 }, (_, i) => ({ ...post, id: i + 1 })),
          meta: { pagination: { count: 21 } },
        },
      });
    }
    if (path.includes("/media/search"))
      return send({
        results: [{ ...media, id: "200_movie", tmdb_id: 200, title: "Dune" }],
        total_pages: 1,
        page: 1,
      });
    if (path.includes("/media/movies/")) return send(media);
    if (path.endsWith("/media/genres")) return send({ movies: [], tv: [] });
    if (path.includes("/media/discover/")) return send({ results: [], total_pages: 1, page: 1 });
    if (path.endsWith("/unread-count")) return send({ unread_count: 0 });
    if (path.endsWith("/state")) return send({ user_reaction: null });
    if (path.includes("/watchlist/toggle/")) return send({ in_watchlist: false });
    return send([]);
  });
  const page = await context.newPage();
  page.setDefaultTimeout(15000);
  page.on("pageerror", (error) => errors.push(error.message));
  await page.goto(`${base}/profile`);
  await page.getByRole("button", { name: "Account security", exact: true }).click();
  await page.getByLabel("Current password", { exact: true }).fill("current-test");
  await page.getByLabel("New password", { exact: true }).fill("new-test-password");
  await page.getByLabel("Confirm new password").fill("new-test-password");
  await page.getByRole("button", { name: "Change password", exact: true }).click();
  await page.getByText("Incorrect current password.", { exact: true }).first().waitFor();
  failPassword = false;
  await page.getByRole("button", { name: "Change password", exact: true }).click();
  await page.getByText("Your password has been changed.").waitFor();
  assert.equal(await page.getByLabel("Current password", { exact: true }).inputValue(), "");
  await page.getByRole("button", { name: "My ratings", exact: true }).click();
  await page.getByRole("spinbutton", { name: "Rating for Arrival" }).fill("3");
  await page.getByLabel("Find titles to rate").fill("Dune");
  await page.getByRole("button", { name: "Search titles", exact: true }).click();
  await page.getByRole("button", { name: "Add Dune to ratings" }).click();
  await page.getByRole("spinbutton", { name: "Rating for Dune" }).fill("5");
  await page.getByRole("button", { name: "Save rating changes (2)" }).click();
  await page.getByRole("alert").filter({ hasText: "Couldn’t finish updating" }).waitFor();
  assert.equal(
    await page.getByRole("spinbutton", { name: "Rating for Arrival" }).inputValue(),
    "3",
  );
  failBulk = false;
  await page.getByRole("button", { name: "Save rating changes (2)" }).click();
  await page.getByText("Your ratings were saved.", { exact: true }).waitFor();
  assert.deepEqual(writes.findLast((item) => item.path.endsWith("/ratings/bulk")).body, {
    items: [
      { media: "100_movie", rate: 3 },
      { media: "200_movie", rate: 5 },
    ],
  });
  await page.getByRole("button", { name: "Remove rating for Dune" }).click();
  await page.getByText("Rating removed.", { exact: true }).waitFor();
  await page.getByRole("button", { name: "My posts", exact: true }).click();
  await page.getByRole("button", { name: "Next posts" }).click();
  await page.getByText("Older review", { exact: true }).waitFor();
  await page.goto(`${base}/users/bob`);
  await page.getByRole("button", { name: "Block @bob", exact: true }).click();
  await page.getByRole("button", { name: "Confirm block" }).click();
  await page.getByText("You have blocked this member.").waitFor();
  assert(await page.getByRole("button", { name: "Follow @bob", exact: true }).isDisabled());
  assert.equal(await page.getByRole("link", { name: "Send a message" }).count(), 0);
  await page.goto(`${base}/profile`);
  await page.getByRole("button", { name: "Blocked users", exact: true }).click();
  await page.getByRole("button", { name: "Unblock @bob" }).click();
  await page.getByText("You haven’t blocked anyone.").waitFor();
  await page.goto(`${base}/media/movie/100`);
  await page
    .getByRole("region", { name: "CineBox community rating" })
    .getByText("1 community ratings")
    .waitFor();
  await page.getByRole("button", { name: "Remove rating", exact: true }).click();
  await page.getByText("Your rating was removed.").waitFor();
  await page.getByText("No community ratings yet.").waitFor();
  await page.goto(`${base}/discover`);
  await page.getByRole("heading", { name: "Top rated by CineBox" }).waitFor();
  await page.getByRole("link", { name: "Arrival", exact: true }).waitFor();
  for (const width of [320, 390, 1440]) {
    await page.setViewportSize({ width, height: 900 });
    assert(
      await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth),
      `overflow at ${width}`,
    );
  }
  assert.deepEqual(errors, []);
  console.log(
    "PASS: password validation/success, bulk ratings and failed-save retention, history/summary, rating removal, statistics refresh, top rated, posts pagination, block status and unblock, CSRF, mobile widths",
  );
} finally {
  await browser.close();
}
