// Run against isolated test accounts, never a personal library.
// PLAYWRIGHT_MODULE=/path/to/playwright WATCHLIST_FIXTURE=/path/to/fixture.json node scripts/watchlist.smoke.mjs
import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
const { chromium } = await import(
  process.env.PLAYWRIGHT_MODULE ? `${process.env.PLAYWRIGHT_MODULE}/index.mjs` : "playwright"
);
if (!process.env.WATCHLIST_FIXTURE)
  throw new Error(
    "Provide WATCHLIST_FIXTURE with isolated users (owner, follower, stranger tokens) and a test media object. See components/watchlist/README.md.",
  );
const fixture = JSON.parse(await readFile(process.env.WATCHLIST_FIXTURE, "utf8"));
const { users, media } = fixture;
const base = process.env.TEST_BASE_URL || "http://localhost:3000";
const browser = await chromium.launch({
  executablePath:
    process.env.BROWSER_PATH || "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
  headless: true,
});
const created = [];
try {
  const context = await browser.newContext({ reducedMotion: "reduce" });
  await context.addCookies([
    { name: "access-token", value: users.owner.access, url: base, httpOnly: true },
    {
      name: "refresh-token",
      value: users.owner.refresh,
      domain: new URL(base).hostname,
      path: "/backend/api/v1/auth/",
      httpOnly: true,
    },
  ]);
  // All library, watchlist, reaction and privacy requests use the real API.
  // Only upstream TMDB metadata is deterministic.
  await context.route(`**/backend/api/v1/media/movies/${media.tmdb_id}`, (route) =>
    route.fulfill({ json: { success: true, data: media } }),
  );
  await context.route("**/backend/api/v1/media/search/**", (route) =>
    route.fulfill({ json: { success: true, data: { page: 1, total_pages: 1, results: [media] } } }),
  );
  const page = await context.newPage();
  page.setDefaultTimeout(20000);
  const errors = [];
  page.on("pageerror", (error) => errors.push(error.message));
  const call = async (path, user = users.owner, method = "GET", data) => {
    const response = await context.request.fetch(`${base}/backend/api/v1/${path}`, {
      method,
      headers: user ? { Authorization: `Bearer ${user.access}` } : {},
      data,
    });
    const payload = await response.json().catch(() => null);
    return { status: response.status(), data: payload?.data ?? payload };
  };
  const create = async (name, visibility) => {
    await page.getByRole("button", { name: "New watchlist", exact: true }).click();
    const dialog = page.getByRole("dialog");
    await dialog.getByLabel("List name", { exact: true }).fill(name);
    await dialog.getByLabel(/^Description/).fill("A collection for the films that stay with us.");
    await dialog.locator(`input[value="${visibility}"]`).check();
    await dialog.getByRole("button", { name: "Create watchlist", exact: true }).click();
    await dialog.waitFor({ state: "detached" });
    const link = page
      .getByRole("link")
      .filter({ has: page.getByRole("heading", { name, exact: true }) });
    await link.waitFor();
    const id = Number((await link.getAttribute("href")).split("/").at(-1));
    created.push(id);
    return id;
  };
  await page.goto(`${base}/watchlists`);
  await page.getByRole("heading", { name: "My Watchlist", exact: true }).waitFor();
  const listId = await create("Midnight cinema", "private");
  const destination = await create("Weekend discoveries", "private");
  await page.goto(`${base}/watchlists/${listId}`);
  await page.getByRole("button", { name: "Add titles", exact: true }).click();
  await page.getByLabel("Search movies and series").fill(media.title);
  await page.getByRole("button", { name: "Find titles", exact: true }).click();
  await page.getByRole("button", { name: `Add ${media.title}`, exact: true }).click();
  await page.getByRole("button", { name: `Added ${media.title}`, exact: true }).waitFor();
  await page.getByRole("button", { name: "Done", exact: true }).click();
  await page.getByRole("heading", { name: media.title, exact: true }).waitFor();
  await page.getByRole("button", { name: "Remove", exact: true }).click();
  await page.getByRole("button", { name: "Remove title", exact: true }).click();
  await page.getByRole("dialog").waitFor({ state: "detached" });
  await page.goto(`${base}/media/movie/${media.tmdb_id}`);
  const actions = page.getByRole("button", { name: `Like ${media.title}`, exact: true });
  await actions.click();
  await page.waitForFunction(
    (title) =>
      document.querySelector(`button[aria-label="Like ${title}"]`)?.getAttribute("aria-pressed") ===
      "true",
    media.title,
  );
  await page.getByRole("button", { name: `Dislike ${media.title}`, exact: true }).click();
  await page.waitForFunction(
    (title) =>
      document
        .querySelector(`button[aria-label="Dislike ${title}"]`)
        ?.getAttribute("aria-pressed") === "true",
    media.title,
  );
  assert.equal(await actions.getAttribute("aria-pressed"), "false");
  await page.reload();
  await page.waitForFunction(
    (title) =>
      document
        .querySelector(`button[aria-label="Dislike ${title}"]`)
        ?.getAttribute("aria-pressed") === "true",
    media.title,
  );
  await page.getByRole("button", { name: `Dislike ${media.title}`, exact: true }).click();
  await page.waitForFunction(
    (title) =>
      document
        .querySelector(`button[aria-label="Dislike ${title}"]`)
        ?.getAttribute("aria-pressed") === "false",
    media.title,
  );
  await page.getByRole("button", { name: `Save ${media.title}`, exact: true }).click();
  assert.equal((await call(`watchlist/toggle/${media.id}`)).data.in_watchlist, false);
  assert.equal(await page.locator(`[aria-label="Actions for ${media.title}"] button`).count(), 3);
  const chooser = page.getByRole("dialog");
  await chooser.getByRole("button", { name: /Midnight cinema/ }).click();
  await page.waitForFunction(() =>
    [...document.querySelectorAll("dialog button")].some(
      (button) =>
        button.textContent.includes("Midnight cinema") &&
        button.getAttribute("aria-pressed") === "true",
    ),
  );
  await chooser.getByRole("button", { name: "Done", exact: true }).click();
  await page.goto(`${base}/watchlists/${listId}`);
  await page.getByRole("heading", { name: media.title, exact: true }).waitFor();
  // Make this list the default, verify deletion is blocked, then restore the prior default.
  const defaultId = (await call("watchlist/mine")).data.find((list) => list.is_default).id;
  await page.getByRole("button", { name: "Make default", exact: true }).click();
  await page.getByText("This is now your default watchlist.", { exact: true }).waitFor();
  await page.waitForFunction(() =>
    [...document.querySelectorAll("button")].some(
      (button) => button.textContent.includes("Delete list") && button.disabled,
    ),
  );
  assert.equal((await call(`watchlist/${listId}`, users.owner, "DELETE")).status, 400);
  await call(`watchlist/${defaultId}/set-default`, users.owner, "POST");
  await page.reload();
  await page.getByRole("heading", { name: media.title, exact: true }).waitFor();
  await page.getByLabel(`Watch status for ${media.title}`).selectOption("completed");
  await page.getByText("Watch status updated.", { exact: true }).waitFor();
  await page.getByRole("heading", { name: media.title, exact: true }).waitFor();
  assert.equal((await call(`watchlist/${listId}/stats`)).data.completed, 1);
  await page.getByRole("button", { name: "Edit list", exact: true }).click();
  await page.getByRole("dialog").locator('input[value="followers_only"]').check();
  await page.getByRole("button", { name: "Save changes", exact: true }).click();
  await page.getByRole("dialog").waitFor({ state: "detached" });
  assert.equal((await call(`watchlist/${listId}`, users.follower)).status, 200);
  assert.equal((await call(`watchlist/${listId}`, users.stranger)).status, 403);
  assert.equal((await call(`watchlist/${listId}`, null)).status, 403);
  assert.equal(
    (await call(`watchlist/${listId}`, users.stranger, "PATCH", { name: "Forbidden" })).status,
    403,
  );
  await page.getByRole("button", { name: "Edit list", exact: true }).click();
  await page.getByRole("dialog").locator('input[value="public"]').check();
  await page.getByRole("button", { name: "Save changes", exact: true }).click();
  await page.getByRole("dialog").waitFor({ state: "detached" });
  assert.equal((await call(`watchlist/${listId}`, null)).status, 200);
  // Prime another viewer's list cache, then revoke access.
  await call(`watchlist/user/${users.owner.username}`, users.stranger);
  await page.getByRole("button", { name: "Edit list", exact: true }).click();
  await page.getByRole("dialog").locator('input[value="private"]').check();
  await page.getByRole("button", { name: "Save changes", exact: true }).click();
  await page.getByRole("dialog").waitFor({ state: "detached" });
  assert.equal((await call(`watchlist/${listId}`, users.follower)).status, 403);
  assert(
    !(await call(`watchlist/user/${users.owner.username}`, users.stranger)).data.some(
      (list) => list.id === listId,
    ),
  );
  await page.getByLabel("Search titles in this watchlist").fill("not-a-match");
  await page.getByRole("button", { name: "Search titles", exact: true }).click();
  await page.getByRole("heading", { name: "No titles match just yet." }).waitFor();
  await page.getByRole("button", { name: "All titles", exact: true }).click();
  await page.getByRole("heading", { name: media.title, exact: true }).waitFor();
  for (const width of [320, 390, 768, 1440]) {
    await page.setViewportSize({ width, height: 1000 });
    assert(
      await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth),
      `Overflow at ${width}px`,
    );
  }
  await page.screenshot({ path: "/private/tmp/cinebox-watchlist-desktop.png", fullPage: true });
  await page.setViewportSize({ width: 390, height: 844 });
  await page.screenshot({ path: "/private/tmp/cinebox-watchlist-mobile.png", fullPage: true });
  await page.getByRole("button", { name: "Move to…", exact: true }).click();
  await page.getByLabel("Destination watchlist").selectOption(String(destination));
  await page.getByRole("button", { name: "Move title", exact: true }).click();
  await page.getByRole("dialog").waitFor({ state: "detached" });
  assert.equal((await call(`watchlist/${destination}/items`)).data[0].status, "completed");
  await page.getByRole("button", { name: "Delete list", exact: true }).click();
  await page.getByRole("button", { name: "Delete watchlist", exact: true }).click();
  await page.waitForURL("**/watchlists");
  assert.equal((await call(`watchlist/${listId}`)).status, 404);
  await page.goto(`${base}/media/movie/${media.tmdb_id}`);
  await page.getByRole("button", { name: `Saved ${media.title}`, exact: true }).click();
  await page
    .getByRole("dialog")
    .getByRole("button", { name: /Weekend discoveries/ })
    .click();
  await page.waitForFunction(() =>
    [...document.querySelectorAll("dialog button")].some(
      (button) =>
        button.textContent.includes("Weekend discoveries") &&
        button.getAttribute("aria-pressed") === "false",
    ),
  );
  await page.getByRole("button", { name: "Done", exact: true }).click();
  await page.getByRole("dialog").waitFor({ state: "detached" });
  assert.equal((await call(`watchlist/toggle/${media.id}`)).data.in_watchlist, false);
  for (const path of ["/home", "/discover"]) {
    await page.goto(`${base}${path}`);
    await page.locator("main").waitFor();
    assert.equal(await page.locator('[aria-label^="Actions for "]').count(), 0);
  }
  assert.deepEqual(errors, []);
  console.log(
    "PASS: real reactions and clearing, save/default/chooser, custom lists, status/stats, search, move, delete, private/public/follower access, immediate revocation, reload persistence and mobile layouts.",
  );
} finally {
  await browser.close();
}
