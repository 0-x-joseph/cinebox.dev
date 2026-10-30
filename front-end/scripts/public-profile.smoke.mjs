import assert from "node:assert/strict";
import { chromium } from "playwright";
const base = process.env.TEST_BASE_URL || "http://localhost:3000";
const browser = await chromium.launch({ headless: true });
const member = {
  id: 2,
  username: "amira",
  display_name: "Amira",
  bio: "Stories worth sharing.",
  avatar: null,
  timezone: "UTC",
  created_at: "2026-01-01T00:00:00Z",
};
const me = { ...member, id: 1, username: "viewer", is_private: false };
let followed = false,
  blocked = false,
  guest = false,
  failComments = false;
let privateFetched = false;
const calls = [];
const comment = (id) => ({
  id,
  author: "2",
  author_username: "amira",
  media: id === 2 ? "101_tv" : "101_movie",
  media_title: "A real movie",
  tmdb_id: 101,
  media_poster: null,
  media_year: 2024,
  title: "A thought",
  body: id === 1 ? "SECRET SPOILER BODY" : "Another comment. ".repeat(20),
  is_spoiler: id === 1,
  created_at: "2026-01-01T00:00:00Z",
  upvotes: 3,
  replies_count: 2,
  my_vote: null,
});
try {
  const context = await browser.newContext({ reducedMotion: "reduce" });
  await context.addInitScript(() => localStorage.setItem("theme", "dark"));
  await context.addCookies([{ name: "csrftoken", value: "test", url: base }]);
  await context.route("**/backend/api/v1/**", async (route) => {
    const url = new URL(route.request().url()),
      path = url.pathname.replace(/\/$/, "");
    calls.push(path + url.search);
    if (path.includes("/watchlist/user/") && !path.endsWith("/public")) privateFetched = true;
    const reply = (data, status = 200) =>
      route.fulfill({
        status,
        json:
          data && Array.isArray(data.results)
            ? {
                success: status < 400,
                data: data.results,
                meta: { pagination: { count: data.count, next: data.next ?? null } },
              }
            : { success: status < 400, data },
      });
    if (path.endsWith("/users/me")) return reply(me, guest ? 401 : 200);
    if (path.endsWith("/auth/token/refresh")) return reply({}, 401);
    if (path.endsWith("/users/missing")) return reply({}, 404);
    if (path.endsWith("/users/private")) return route.fulfill({ status: 204 });
    if (path.endsWith("/users/amira")) return reply(member);
    if (path.endsWith("/notifications/unread-count")) return reply({ unread_count: 0 });
    if (path.endsWith("/media/library")) return reply({ saved: [], reactions: [] });
    if (path.includes("/blocks/") && path.endsWith("/status"))
      return reply({ is_blocked: blocked, has_blocked: blocked, is_blocked_by: false });
    if (path.endsWith("/followers/amira/count")) return reply({ followers: followed ? 6 : 5 });
    if (path.endsWith("/followings/viewer"))
      return reply({
        results: followed ? [{ following: member }] : [],
        count: followed ? 1 : 0,
        next: null,
      });
    if (path.endsWith("/toggle-follow/2")) {
      followed = !followed;
      return reply({ status: followed ? "followed" : "unfollowed" });
    }
    if (path.endsWith("/followers/amira")) {
      const page = Number(url.searchParams.get("page"));
      return reply({
        results: [{ follower: { ...me, username: `follower${page}` } }],
        count: 5,
        next: page === 1 ? "?page=2" : null,
      });
    }
    if (path.endsWith("/watchlist/user/amira/public")) {
      privateFetched ||= !path.endsWith("/public");
      const page = Number(url.searchParams.get("page"));
      return reply({
        results: [
          {
            id: page,
            name: page === 1 ? "Cinema collection" : "Second list",
            owner_username: "amira",
            visibility: "public",
            item_count: 4,
          },
        ],
        count: 2,
        next: page === 1 ? "?page=2" : null,
      });
    }
    if (/\/watchlist\/\d+$/.test(path)) return reply({ items: [] });
    if (path.endsWith("/posts/user/amira/movies")) {
      assert.equal(url.searchParams.get("include_tv"), "true");
      if (failComments) return reply({}, 503);
      const offset = Number(url.searchParams.get("offset"));
      return reply({ results: offset ? [comment(1), comment(2)] : [comment(1)], count: 3 });
    }
    return reply({});
  });
  const page = await context.newPage();
  const errors = [];
  page.on("pageerror", (error) => errors.push(error.message));
  await page.goto(`${base}/users/amira`);
  await page
    .getByRole("heading", { name: "Amira", exact: true })
    .waitFor({ timeout: 15000 })
    .catch(async (error) => {
      console.error(await page.locator("body").innerText(), calls, errors);
      throw error;
    });
  await page.getByText("Cinema collection", { exact: true }).waitFor();
  await page.getByRole("link", { name: "View discussion" }).first().waitFor();
  assert.equal(await page.locator("article img").count(), 0, "Profile comments are text-only");
  assert.equal(
    await page.getByRole("link", { name: "View discussion" }).first().getAttribute("href"),
    "/media/movie/101#discussion",
  );
  assert.equal(await page.getByText("SECRET SPOILER BODY", { exact: true }).count(), 0);
  await page.getByRole("button", { name: "Spoiler · Reveal comment" }).click();
  await page.getByText("SECRET SPOILER BODY", { exact: true }).waitFor();
  await page.getByRole("button", { name: "Hide spoiler" }).click();
  await page.getByRole("button", { name: "Load more comments" }).click();
  await page.getByText("Another comment. ".repeat(20).trim(), { exact: true }).waitFor();
  await page.getByRole("button", { name: "See more", exact: true }).click();
  await page.getByRole("button", { name: "See less", exact: true }).click();
  assert.equal(
    await page.getByRole("link", { name: "View discussion" }).nth(1).getAttribute("href"),
    "/media/tv/101#discussion",
  );
  assert.equal(await page.getByRole("button", { name: "Spoiler · Reveal comment" }).count(), 1);
  await page.getByRole("button", { name: "Follow @amira", exact: true }).click();
  await page.getByRole("button", { name: "Unfollow @amira", exact: true }).waitFor();
  await page.getByRole("button", { name: "View followers", exact: true }).click();
  await page.getByRole("dialog").getByRole("button", { name: "Load more" }).click();
  await page.getByRole("dialog").getByText("@follower2", { exact: true }).waitFor();
  await page.keyboard.press("Escape");
  assert.equal(await page.getByRole("dialog").count(), 0);
  assert.equal(
    await page
      .getByRole("button", { name: "View followers", exact: true })
      .evaluate((el) => el === document.activeElement),
    true,
  );
  await page
    .getByRole("navigation", { name: "Public profile sections" })
    .getByRole("button", { name: "Public watchlists", exact: true })
    .click();
  await page.getByRole("button", { name: "Load more watchlists" }).click();
  await page.getByText("Second list", { exact: true }).waitFor();
  await page.getByRole("button", { name: "Overview", exact: true }).click();
  for (const width of [320, 390, 768, 1440]) {
    await page.setViewportSize({ width, height: 1000 });
    assert(
      await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth),
      `Overflow at ${width}`,
    );
  }
  await page.evaluate(() => window.scrollTo(0, 0));
  await page.screenshot({ path: "/tmp/cinebox-public-profile.png", fullPage: true });
  assert.equal(privateFetched, false);
  assert.equal(
    calls.some((path) => path.includes("/following/amira")),
    false,
  );
  failComments = true;
  await page.reload();
  await page.getByText("Comments couldn’t be loaded.", { exact: false }).waitFor();
  failComments = false;
  await page.getByRole("button", { name: "Try again", exact: true }).click();
  await page.getByRole("button", { name: "Spoiler · Reveal comment" }).waitFor();
  blocked = true;
  const before = calls.filter(
    (path) => path.includes("/posts/user/") || path.includes("/watchlist/user/"),
  ).length;
  await page.reload();
  await page.getByText("This member’s activity is unavailable while blocked.").waitFor();
  assert.equal(
    calls.filter((path) => path.includes("/posts/user/") || path.includes("/watchlist/user/"))
      .length,
    before,
  );
  await page.goto(`${base}/users/missing`);
  await page.getByRole("heading", { name: "Profile not found." }).waitFor();
  await page.goto(`${base}/users/private`);
  await page.getByRole("heading", { name: "This profile is private." }).waitFor();
  guest = true;
  await page.goto(`${base}/users/amira`);
  await page.getByRole("link", { name: "Sign in to continue" }).waitFor();
  assert.deepEqual(errors, []);
  console.log(
    "Public profile smoke passed: tabs, follow, followers pagination/focus, public-only lists, comment deduplication/spoilers/retry, privacy states, and responsive widths.",
  );
} finally {
  await browser.close();
}
