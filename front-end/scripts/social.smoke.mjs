// PLAYWRIGHT_MODULE=/path/to/playwright node scripts/social.smoke.mjs
import assert from "node:assert/strict";
import { join } from "node:path";
import { tmpdir } from "node:os";
const { chromium } = await import(
  process.env.PLAYWRIGHT_MODULE ? `${process.env.PLAYWRIGHT_MODULE}/index.mjs` : "playwright"
);
const browser = await chromium.launch({
  headless: true,
  ...(process.env.BROWSER_PATH ? { executablePath: process.env.BROWSER_PATH } : {}),
});
const base = process.env.TEST_BASE_URL || "http://localhost:3000";
const member = {
  id: "91b8c9d2-7f61-4c37-a922-1af2631ea805",
  username: "amira",
  display_name: "Amira Bennani",
  avatar: null,
  bio: "One more episode. One more conversation.\nCollecting stories that stay with me.",
  timezone: "Africa/Casablanca",
  followers_count: 21,
  following_count: 8,
};
const me = {
  ...member,
  id: "db6d5166-fc91-467e-bba1-b008c8d4efef",
  username: "taha",
  display_name: "Taha Raouf",
  email: "test@example.com",
  is_private: false,
  language: "en",
};
let followed = false,
  posts = 0,
  refreshes = 0,
  failToggle = false,
  failList = false;
const pages = [];
try {
  const context = await browser.newContext({ reducedMotion: "reduce" });
  await context.addCookies([{ name: "csrftoken", value: "test-csrf", url: base }]);
  await context.route("**/backend/api/v1/**", async (route) => {
    const request = route.request(),
      url = new URL(request.url()),
      path = url.pathname.replace(/\/$/, "");
    const reply = (data, status = 200) =>
      route.fulfill({
        status,
        json: data.results
          ? {
              success: status < 400,
              data: data.results,
              meta: { pagination: { count: data.count, next: data.next } },
            }
          : { success: status < 400, data },
      });
    if (path.endsWith("/auth/token/refresh")) {
      refreshes++;
      return reply({});
    }
    if (refreshes === 0) return reply({}, 401);
    if (path.endsWith("/notifications/unread-count")) return reply({ unread_count: 0 });
    if (path.includes("/social/blocks/") && path.endsWith("/status"))
      return reply({
        user_id: member.id,
        is_blocked: false,
        has_blocked: false,
        is_blocked_by: false,
      });
    if (path.endsWith("/auth/mfa/status")) return reply({ mfa_enabled: false });
    if (path.endsWith("/auth/passkeys")) return reply([]);
    if (path.endsWith("/media/library")) return reply({ saved: [], reactions: [] });
    if (path.endsWith("/users/me")) return reply(me);
    if (path.endsWith("/users/hidden")) return route.fulfill({ status: 204 });
    if (path.endsWith("/users/missing")) return reply({}, 404);
    if (path.endsWith("/users/amira")) return reply(member);
    if (path.endsWith("/count"))
      return reply(
        path.includes("/followers/") ? { followers: 21 + Number(followed) } : { following: 8 },
      );
    if (path.includes("/toggle-follow/")) {
      assert.equal(request.method(), "POST");
      assert(path.endsWith(`/${member.id}`));
      assert.equal(request.headers()["x-csrftoken"], "test-csrf");
      posts++;
      followed = !followed;
      if (failToggle) {
        failToggle = false;
        return route.abort("failed");
      }
      await new Promise((resolve) => setTimeout(resolve, 150));
      return reply({ status: followed ? "followed" : "unfollowed" });
    }
    if (path.endsWith("/followings/taha")) {
      const page = Number(url.searchParams.get("page"));
      pages.push(page);
      return reply({
        count: 21,
        next: page === 1 ? "https://localhost/api/v1/social/followings/taha/?page=2" : null,
        results: page === 2 && followed ? [{ id: 90, follower: me, following: member }] : [],
      });
    }
    if (path.endsWith("/followers/amira")) {
      if (failList) return reply({}, 503);
      const page = Number(url.searchParams.get("page"));
      return reply({
        count: 21,
        next: page === 1 ? "https://localhost/api/v1/social/followers/amira/?page=2" : null,
        results: [
          {
            id: page,
            follower: { ...me, username: `member${page}`, display_name: `Member ${page}` },
            following: member,
          },
        ],
      });
    }
    if (path.endsWith("/followings/amira")) return reply({ count: 0, next: null, results: [] });
    throw new Error(`Unexpected API request: ${path}`);
  });
  const page = await context.newPage();
  const errors = [];
  page.on("pageerror", (error) => errors.push(error.message));
  await page.goto(`${base}/users/amira`);
  await page.getByRole("heading", { name: member.display_name, exact: true }).waitFor();
  const follow = page.getByRole("button", { name: "Follow @amira", exact: true });
  await follow.waitFor();
  await page.waitForFunction(
    () => !document.querySelector('button[aria-label="Follow @amira"]').disabled,
  );
  assert.equal(refreshes, 1);
  assert(pages.includes(2));
  await follow.dblclick();
  await page.getByRole("button", { name: "Unfollow @amira" }).waitFor();
  assert.equal(posts, 1);
  assert.match(
    await page.getByRole("button", { name: "View followers", exact: true }).innerText(),
    /22/,
  );
  await page.reload();
  await page.getByRole("button", { name: "Unfollow @amira" }).waitFor();
  await page.waitForFunction(
    () => !document.querySelector('button[aria-label="Unfollow @amira"]').disabled,
  );
  failToggle = true;
  await page.getByRole("button", { name: "Unfollow @amira" }).click();
  await page.getByRole("button", { name: "Refresh connection" }).click();
  await follow.waitFor();
  assert.equal(posts, 2);
  assert.equal(followed, false);
  failList = true;
  const followers = page.getByRole("button", { name: "View followers", exact: true });
  await followers.click();
  const dialog = page.getByRole("dialog");
  await dialog.getByRole("alert").waitFor();
  failList = false;
  await dialog.getByRole("button", { name: "Try again" }).click();
  await dialog.getByText("Member 1", { exact: true }).waitFor();
  await dialog.getByRole("button", { name: "Load more" }).click();
  await dialog.getByText("Member 2", { exact: true }).waitFor();
  assert.equal(await dialog.getByRole("link").count(), 2);
  await page.keyboard.press("Escape");
  await dialog.waitFor({ state: "detached" });
  assert(
    await followers.evaluate((element) => element === document.activeElement),
    "Dialog restores trigger focus",
  );
  await page.getByRole("button", { name: "View following", exact: true }).click();
  await page.getByText("There’s room for good company.").waitFor();
  await page.getByRole("button", { name: "Close connections" }).click();
  for (const width of [320, 390, 768, 1440]) {
    await page.setViewportSize({ width, height: 1000 });
    assert(
      await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth),
      `Overflow at ${width}px`,
    );
  }
  await page.screenshot({ path: join(tmpdir(), "cinebox-social-desktop.png"), fullPage: true });
  await page.setViewportSize({ width: 390, height: 844 });
  await page.screenshot({ path: join(tmpdir(), "cinebox-social-mobile.png"), fullPage: true });
  await page.getByLabel("Member username").fill("@missing");
  await page.getByRole("button", { name: "Find member" }).click();
  await page.getByText("This profile couldn’t be found.").waitFor();
  await page.goto(`${base}/users/hidden`);
  await page.getByRole("heading", { name: "This profile is private." }).waitFor();
  await page.goto(`${base}/users/taha`);
  await page.getByRole("link", { name: "Edit profile" }).waitFor();
  assert.equal(await page.getByRole("button", { name: /^Follow @/ }).count(), 0);
  await page.getByRole("link", { name: "Edit profile" }).click();
  await page.getByLabel("Display name", { exact: true }).waitFor();
  assert.equal(
    await page.getByLabel("Display name", { exact: true }).inputValue(),
    me.display_name,
  );
  await page.getByRole("link", { name: "Public profile", exact: true }).click();
  await page.getByRole("heading", { name: me.display_name, exact: true }).waitFor();
  const guest = await browser.newContext({ reducedMotion: "reduce" });
  const guestPage = await guest.newPage();
  await guestPage.goto(`${base}/users/amira`);
  await guestPage.getByRole("link", { name: "Sign in to continue" }).waitFor();
  assert.deepEqual(errors, []);
  console.log(
    "PASS: refresh, follow/unfollow, duplicate-click guard, persisted relationship, lost-response reconciliation, counts, paginated lists, retry, empty state, focus restoration, responsive layouts, lookup, private/missing/self/guest profiles.",
  );
} finally {
  await browser.close();
}
