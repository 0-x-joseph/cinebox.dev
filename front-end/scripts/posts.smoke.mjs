// PLAYWRIGHT_MODULE=/path/to/playwright node scripts/posts.smoke.mjs
import assert from "node:assert/strict";
import { join } from "node:path";
import { tmpdir } from "node:os";
const { chromium } = await import(
  process.env.PLAYWRIGHT_MODULE ? `${process.env.PLAYWRIGHT_MODULE}/index.mjs` : "playwright"
);
const browser = await chromium.launch({
  headless: true,
});
const base = process.env.TEST_BASE_URL || "http://localhost:3002";
const movie = {
  id: "550_movie",
  tmdb_id: 550,
  media_type: "movie",
  title: "Fight Club",
  genres: [],
  overview: "An unexpected friendship changes everything.",
  vote_average: 8.4,
  poster_path: null,
  backdrop_path: null,
  release_date: "1999-10-15",
  adult: false,
};
const seed = (id, fields = {}) => ({
  id,
  author: "test-author",
  author_username: "amira",
  media: movie.id,
  parent: null,
  root: id,
  path: String(id),
  depth: 0,
  title: `A different take ${id}`,
  body: "The quieter moments stayed with me more than the big reveal.",
  is_deleted: false,
  upvotes: 4,
  downvotes: 1,
  score: 3,
  my_vote: 0,
  replies_count: 0,
  created_at: "2026-09-24T12:00:00Z",
  updated_at: "2026-09-24T12:00:00Z",
  ...fields,
});
let records = [
  seed(1, { title: "What did you notice on a second watch?", replies_count: 1 }),
  ...Array.from({ length: 10 }, (_, i) => seed(i + 2)),
  seed(12, {
    author_username: "taha",
    parent: 1,
    root: 1,
    depth: 1,
    title: "",
    body: "The sound design changes everything.",
    path: "1.12",
  }),
];
records.find((post) => post.id === 2).body =
  "There is more to this scene than it first seems.\n".repeat(12);
let failCreate = true,
  failFeed = false,
  failThread = true,
  failVote = false,
  creates = 0,
  refreshes = 0;
const offsets = [],
  sorts = [],
  errors = [];
let page;
try {
  const context = await browser.newContext({ reducedMotion: "reduce" });
  await context.addCookies([{ name: "csrftoken", value: "test-csrf", url: base }]);
  async function routeApi(route) {
    const req = route.request(),
      url = new URL(req.url()),
      path = url.pathname.replace(/\/$/, "");
    const send = (data, status = 200, pagination) =>
      route.fulfill({
        status,
        json: {
          success: status < 400,
          data: status < 400 ? data : null,
          errors: status < 400 ? null : data,
          ...(pagination ? { meta: { pagination } } : {}),
        },
      });
    if (path.endsWith("/auth/token/refresh")) {
      refreshes++;
      await new Promise((resolve) => setTimeout(resolve, 150));
      return send({});
    }
    if (path.endsWith("/media/movies/550")) return send(movie);
    if (refreshes === 0) return send({}, 401);
    if (path.endsWith("/users/me")) return send({ username: "taha", id: 1 });
    if (path.includes("/watchlist/toggle/")) return send({ in_watchlist: false });
    if (path.includes("/reactions/media/")) return send({ user_reaction: null });
    if (path.endsWith("/feed")) {
      if (failFeed) return send({}, 503);
      assert(path.includes("/550_movie/"));
      const offset = Number(url.searchParams.get("offset")),
        limit = Number(url.searchParams.get("limit")),
        sort = url.searchParams.get("sort");
      offsets.push(offset);
      sorts.push(sort);
      const roots = records
        .filter((p) => p.parent === null)
        .sort((a, b) =>
          sort === "new" ? b.id - a.id : sort === "top" ? b.score - a.score : a.id - b.id,
        );
      return send(roots.slice(offset, offset + limit), 200, {
        count: roots.length,
        next:
          offset + limit < roots.length
            ? `https://localhost/api/v1/posts/media/550_movie/feed/?offset=${offset + limit}`
            : null,
        previous: null,
      });
    }
    if (path.endsWith("/posts") && req.method() === "POST") {
      creates++;
      const data = req.postDataJSON();
      assert.equal(data.media, "550_movie");
      assert(data.title.trim());
      assert.equal(data.title, "The ending deserves another look");
      assert.equal(data.body, "What do you make of the final scene?");
      if (failCreate) {
        failCreate = false;
        return send({ title: ["Please choose another title."] }, 400);
      }
      const post = seed(100, { ...data, author_username: "taha" });
      records.unshift(post);
      return send(post, 201);
    }
    const match =
      /\/posts\/(\d+)(?:\/(thread|reply|edit|delete|vote\/remove|vote|upvote|downvote))?$/.exec(
        path,
      );
    if (match) {
      const id = Number(match[1]),
        action = match[2],
        post = records.find((p) => p.id === id);
      assert(post);
      if (action === "thread") {
        if (failThread) {
          failThread = false;
          return send({}, 503);
        }
        return send(
          records
            .filter((p) => p.id === id || p.root === id)
            .sort((a, b) => a.path.localeCompare(b.path)),
        );
      }
      if (action === "reply") {
        assert.equal(req.method(), "POST");
        const data = req.postDataJSON();
        assert.deepEqual(Object.keys(data), ["body"]);
        const reply = seed(101, {
          author_username: "taha",
          parent: id,
          root: post.root,
          depth: post.depth + 1,
          title: "",
          body: data.body,
          path: `${post.path}.101`,
        });
        records.push(reply);
        records.find((p) => p.id === post.root).replies_count++;
        return send(reply, 201);
      }
      if (action === "edit") {
        assert.equal(req.method(), "PATCH");
        Object.assign(post, req.postDataJSON(), { updated_at: "2026-09-24T14:00:00Z" });
        return send(post);
      }
      if (action === "delete") {
        assert.equal(req.method(), "DELETE");
        Object.assign(post, { is_deleted: true, title: "", body: "" });
        return send(post);
      }
      if (["vote", "upvote", "downvote", "vote/remove"].includes(action)) {
        assert.equal(req.method(), action === "vote/remove" ? "DELETE" : "POST");
        if (failVote) {
          failVote = false;
          await new Promise((resolve) => setTimeout(resolve, 250));
          return send({}, 503);
        }
        const value =
          action === "vote/remove"
            ? 0
            : action === "upvote"
              ? 1
              : action === "downvote"
                ? -1
                : req.postDataJSON().value;
        const previous = post.my_vote;
        post.score -= previous;
        post.my_vote = previous === value ? 0 : value;
        post.score += post.my_vote;
        post.upvotes += Number(post.my_vote === 1) - Number(previous === 1);
        post.downvotes += Number(post.my_vote === -1) - Number(previous === -1);
        await new Promise((resolve) => setTimeout(resolve, 150));
        return send({
          post_id: id,
          score: post.score,
          upvotes: post.upvotes,
          downvotes: post.downvotes,
          user_vote: post.my_vote,
        });
      }
    }
    throw new Error(`Unexpected request: ${req.method()} ${path}`);
  }
  await context.route("**/backend/api/v1/**", routeApi);
  page = await context.newPage();
  page.setDefaultTimeout(15000);
  page.on("pageerror", (e) => errors.push(e.message));
  page.on("console", (message) => {
    if (message.type() === "error" && !message.text().startsWith("Failed to load resource:"))
      errors.push(message.text());
  });
  await page.goto(`${base}/media/movie/550`);
  const section = page.getByRole("region", { name: /The conversation/ });
  const composer = section.getByRole("form", { name: "Start a discussion" });
  await composer.waitFor();
  assert.equal(refreshes, 1);
  assert(await composer.getByRole("button", { name: "Post", exact: true }).isDisabled());
  const longPost = section.locator("#post-2");
  await longPost.getByRole("button", { name: "Show more" }).click();
  assert.equal(
    await longPost.getByRole("button", { name: "Show less" }).getAttribute("aria-expanded"),
    "true",
  );
  await longPost.getByRole("button", { name: "Show less" }).click();
  await section.getByRole("button", { name: "Load more discussions" }).click();
  await section.getByRole("heading", { name: "A different take 11", exact: true }).waitFor();
  assert(offsets.includes(10));
  await section.getByRole("button", { name: "Latest", exact: true }).click();
  await page.waitForFunction(() => document.querySelector("#discussion article")?.id === "post-11");
  assert(sorts.includes("new"));
  await composer.getByLabel("Your post").fill("a".repeat(301));
  assert(await composer.getByRole("button", { name: "Post", exact: true }).isDisabled());
  await composer
    .getByLabel("Your post")
    .fill("The ending deserves another look\nWhat do you make of the final scene?");
  await composer.getByRole("button", { name: "Post", exact: true }).click();
  await composer.getByText("Please choose another title.").waitFor();
  assert.equal(
    await composer.getByLabel("Your post").inputValue(),
    "The ending deserves another look\nWhat do you make of the final scene?",
  );
  await composer.getByLabel("Your post").press("Control+Enter");
  const own = section.locator("#post-100");
  await own.waitFor();
  assert.equal(creates, 2);
  await own.getByRole("button", { name: "Upvote", exact: true }).click();
  await own.getByRole("button", { name: "Remove upvote", exact: true }).waitFor();
  assert.equal(await own.getByLabel("Score: 4").innerText(), "4");
  await own.screenshot({ path: join(tmpdir(), "cinebox-post-liked.png") });
  await own.getByRole("button", { name: "Remove upvote", exact: true }).click();
  await own.getByRole("button", { name: "Upvote", exact: true }).waitFor();
  await page.waitForFunction(
    () => !document.querySelector('#post-100 button[aria-label="Upvote"]').disabled,
  );
  assert.equal(await own.getByLabel("Score: 3").innerText(), "3");
  failVote = true;
  await own.getByRole("button", { name: "Upvote", exact: true }).click();
  await own.getByRole("alert").waitFor();
  assert.equal(
    await own.getByLabel("Score: 3").innerText(),
    "3",
    "Failed vote rolls back its count",
  );
  assert.equal(
    await own.getByRole("button", { name: "Upvote", exact: true }).getAttribute("aria-pressed"),
    "false",
  );
  await own.getByRole("button", { name: "Downvote", exact: true }).click();
  await own.getByRole("button", { name: "Remove downvote" }).waitFor();
  await own.getByRole("button", { name: "Remove downvote" }).click();
  await own.getByRole("button", { name: "Downvote", exact: true }).waitFor();
  await own.getByRole("button", { name: "Post options" }).click();
  await page.getByRole("menuitem", { name: "Edit post" }).click();
  assert(
    await own.getByLabel("Your post").evaluate((element) => element === document.activeElement),
  );
  await own
    .getByLabel("Your post")
    .fill("A second look at the ending\nWhat do you make of the final scene?");
  await own.getByRole("button", { name: "Save changes" }).click();
  await own.getByRole("heading", { name: "A second look at the ending" }).waitFor();
  await page.waitForFunction(() => document.activeElement?.id === "post-100");
  await section.getByRole("button", { name: "Trending", exact: true }).click();
  const other = section.locator("#post-1");
  await other.waitFor();
  assert.equal(await other.getByRole("button", { name: "Post options" }).count(), 0);
  await section.getByRole("button", { name: "View 1 reply", exact: true }).click();
  await section.getByRole("button", { name: "Retry replies" }).click();
  const reply = section.locator("#post-12");
  await reply.waitFor();
  await reply.getByRole("button", { name: "Reply", exact: true }).click();
  await reply.getByLabel("Your reply").fill("I noticed that too!");
  await reply
    .getByRole("form", { name: "Write a reply" })
    .getByRole("button", { name: "Reply", exact: true })
    .click();
  await section.locator("#post-101").waitFor();
  assert.equal(records.find((p) => p.id === 101).parent, 12);
  assert.equal(records.find((p) => p.id === 101).depth, 2);
  await reply.getByRole("button", { name: "Post options" }).click();
  await page.getByRole("menuitem", { name: "Delete post" }).click();
  await reply.getByRole("button", { name: "Keep post" }).click();
  assert.equal(records.find((p) => p.id === 12).is_deleted, false);
  await reply.getByRole("button", { name: "Post options" }).click();
  await page.getByRole("menuitem", { name: "Delete post" }).click();
  await reply.getByRole("button", { name: "Delete permanently" }).click();
  await reply.getByText(/This post was deleted/).waitFor();
  assert(await section.locator("#post-101").isVisible());
  for (const width of [320, 768, 1024, 1440]) {
    await page.setViewportSize({ width, height: 1000 });
    assert(
      await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth),
      `Overflow at ${width}px`,
    );
  }
  await section.screenshot({ path: join(tmpdir(), "cinebox-discussion-desktop.png") });
  await page.setViewportSize({ width: 390, height: 844 });
  await section.screenshot({ path: join(tmpdir(), "cinebox-discussion-mobile.png") });
  failFeed = true;
  await section.getByRole("button", { name: "Top", exact: true }).click();
  await section.getByRole("button", { name: "Try again", exact: true }).waitFor();
  failFeed = false;
  await section.getByRole("button", { name: "Try again", exact: true }).click();
  await section.locator("#post-1").waitFor();
  const guest = await browser.newContext();
  await guest.addCookies([{ name: "csrftoken", value: "test-csrf", url: base }]);
  await guest.route("**/backend/api/v1/**", routeApi);
  await guest.route("**/backend/api/v1/users/me{,/**}", (route) =>
    route.fulfill({ status: 401, json: { detail: "Guest" } }),
  );
  await guest.route("**/backend/api/v1/auth/token/refresh{,/**}", (route) =>
    route.fulfill({ status: 401, json: { detail: "Guest" } }),
  );
  const guestPage = await guest.newPage();
  guestPage.on("pageerror", (e) => errors.push(e.message));
  await guestPage.goto(`${base}/media/movie/550`);
  await guestPage.getByRole("link", { name: "Join the conversation" }).waitFor();
  assert.match(
    await guestPage.getByRole("link", { name: "Join the conversation" }).getAttribute("href"),
    /next=%2Fmedia%2Fmovie%2F550/,
  );
  await guestPage.locator("#post-1").waitFor();
  assert.match(
    await guestPage
      .locator("#post-1")
      .getByRole("link", { name: "Sign in to upvote" })
      .getAttribute("href"),
    /next=%2Fmedia%2Fmovie%2F550/,
  );
  records = [];
  await guestPage.reload();
  await guestPage.getByText("The first take is yours.").waitFor();
  assert.deepEqual(errors, []);
  console.log(
    "PASS: token refresh, feed/sort/pagination, create failure preserves draft, single-field title/body mapping and length validation, create/edit/delete menus, optimistic votes and rollback, downvote toggle, nested replies, thread/feed retry, guest/empty states and responsive layouts.",
  );
} catch (error) {
  console.error("Smoke test failed:", { url: page?.url(), errors });
  if (page) console.error((await page.locator("body").innerText()).slice(0, 5000));
  throw error;
} finally {
  await browser.close();
}
