import {
  test,
  expect,
  liveEnabled,
  login,
  credentialsReady,
  movieId,
  movieTitle,
  apiWrite,
  dataOf,
} from "../support/live";

test.beforeEach(async ({ context }) => {
  test.skip(!liveEnabled, "Set E2E_REAL_BACKEND=1; no live API calls are made by default");
  await context.addInitScript(() => localStorage.setItem("cinebox:intro-seen", "1"));
});

test("real public homepage, navigation and movie detail", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByRole("button", { name: "Get Started", exact: true })).toBeVisible();
  await page
    .getByRole("navigation", { name: "App navigation" })
    .getByRole("link", { name: "Discover", exact: true })
    .click();
  await expect(page).toHaveURL(/\/discover$/);
  await page.goto(`/media/movie/${movieId}`);
  await expect(page.getByRole("heading", { name: movieTitle, exact: true }).first()).toBeVisible();
  await expect(page.getByRole("link", { name: "Join the conversation" })).toBeVisible();
});

test("real guest protection preserves the destination", async ({ page }) => {
  const session = page.waitForResponse((response) =>
    /\/users\/me\/?$/.test(new URL(response.url()).pathname),
  );
  await page.goto("/profile");
  const guestResponse = await session;
  expect(guestResponse.status(), "Optional session probes return no content for guests").toBe(204);
  expect(guestResponse.headers()["x-cinebox-session-state"]).toBe("guest");
  await expect(page).toHaveURL(/\/login\?next=%2Fprofile$/);
  await expect(page.getByRole("heading", { name: "Welcome back" })).toBeVisible();
});

test("dedicated account signs in and remains signed in after reload", async ({ page }) => {
  test.skip(
    !credentialsReady,
    "Set E2E_USERNAME and E2E_PASSWORD for a dedicated verified test account",
  );
  await login(page);
  await expect(page.getByRole("heading", { name: "A good film is worth saving." })).toBeVisible();
  await page.reload();
  await expect(page.getByRole("heading", { name: "A good film is worth saving." })).toBeVisible();
});

test("save and remove a movie in an isolated watchlist, persisting both changes", async ({
  page,
  owned,
}) => {
  // Do not let the backend make the disposable list the account's first/default list.
  const mine = await dataOf(await page.request.get("/backend/api/v1/watchlist/mine/"));
  const lists = Array.isArray(mine) ? mine : mine.results;
  expect(
    lists.some((list: { is_default: boolean }) => list.is_default),
    "Provision the test account with an existing default list before running mutations",
  ).toBe(true);
  const name = `${owned.prefix}-collection`;
  const list = await dataOf(
    await apiWrite(
      page,
      `watchlist/user/${encodeURIComponent(process.env.E2E_USERNAME!)}`,
      "POST",
      { name, description: "Disposable Playwright collection", visibility: "private" },
    ),
  );
  expect(Number.isSafeInteger(list.id)).toBe(true);
  expect(list.name).toBe(name);
  expect(list.owner_username).toBe(process.env.E2E_USERNAME);
  owned.records.push({ kind: "watchlist", id: list.id });
  expect(list.is_default).toBe(false);
  await page.goto(`/watchlists/${list.id}`);
  await expect(page.getByRole("heading", { name, exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Add titles", exact: true }).click();
  const dialog = page.getByRole("dialog", { name: "Find your next great watch" });
  await dialog.getByLabel("Search movies and series").fill(movieTitle);
  await dialog.getByRole("button", { name: "Find titles" }).click();
  await dialog.getByRole("button", { name: `Add ${movieTitle}`, exact: true }).click();
  await expect(
    dialog.getByRole("button", { name: `Added ${movieTitle}`, exact: true }),
  ).toBeDisabled();
  await dialog.getByRole("button", { name: "Done", exact: true }).click();
  await page.reload();
  const item = page
    .getByRole("article")
    .filter({ has: page.getByRole("heading", { name: movieTitle, exact: true }) });
  await expect(item).toBeVisible();
  await expect(item.getByRole("link")).toHaveAttribute("href", `/media/movie/${movieId}`);
  await item.getByRole("button", { name: "Remove", exact: true }).click();
  await page
    .getByRole("dialog", { name: "Remove this title?" })
    .getByRole("button", { name: "Remove title", exact: true })
    .click();
  await expect(item).toHaveCount(0);
  await page.reload();
  await expect(
    page.getByRole("heading", { name: "The opening credits start with you." }),
  ).toBeVisible();
  await expect(item).toHaveCount(0);
});

test("create, edit and delete an isolated discussion with persistence", async ({ page, owned }) => {
  await page.goto(`/media/movie/${movieId}`);
  const title = `${owned.prefix}-comment`;
  const composer = page.getByRole("form", { name: "Start a discussion" });
  await composer
    .getByLabel("Your post", { exact: true })
    .fill(`${title}\nCreated by an end-to-end test.`);
  await composer.getByRole("button", { name: "Post", exact: true }).click();
  const post = page.getByRole("article", { name: title, exact: true });
  await expect(post).toBeVisible();
  await post.getByRole("button", { name: "Post options" }).click();
  await page.getByRole("menuitem", { name: "Edit post" }).click();
  await expect(page.getByRole("menu")).toHaveCount(0);
  await post
    .getByLabel("Your post", { exact: true })
    .fill(`${title}-edited\nUpdated by the same test.`);
  await post.getByRole("button", { name: "Save changes" }).click();
  await expect(page.getByRole("article", { name: `${title}-edited`, exact: true })).toBeVisible();
  await page.reload();
  await page.getByRole("button", { name: "Latest", exact: true }).click();
  const edited = page.getByRole("article", { name: `${title}-edited`, exact: true });
  await expect(edited).toContainText("Updated by the same test.");
  await edited.getByRole("button", { name: "Post options" }).click();
  await page.getByRole("menuitem", { name: "Delete post" }).click();
  await expect(page.getByRole("menu")).toHaveCount(0);
  const deletion = page.waitForResponse(
    (response) =>
      /\/posts\/\d+\/delete\/?$/.test(new URL(response.url()).pathname) &&
      response.request().method() === "DELETE",
  );
  await edited.getByRole("button", { name: "Delete permanently" }).click();
  expect((await deletion).ok()).toBe(true);
  // Successful UI deletion means no fallback deletion is required.
  owned.records.splice(0, owned.records.length);
  await expect(edited).toHaveCount(0);
  await page.reload();
  const feed = page.waitForResponse(
    (response) =>
      /\/feed\/?$/.test(new URL(response.url()).pathname) &&
      new URL(response.url()).searchParams.get("sort") === "new",
  );
  await page.getByRole("button", { name: "Latest", exact: true }).click();
  expect((await feed).ok()).toBe(true);
  await expect(page.getByRole("status", { name: "Loading discussions" })).toHaveCount(0);
  await expect(page.getByRole("form", { name: "Start a discussion" })).toBeVisible();
  await expect(page.getByRole("article", { name: `${title}-edited`, exact: true })).toHaveCount(0);
});

test("read a public member profile and a public collection", async ({ page, signedIn }) => {
  void signedIn;
  test.skip(
    !process.env.E2E_PUBLIC_USERNAME ||
      !process.env.E2E_PUBLIC_WATCHLIST_ID ||
      !process.env.E2E_PUBLIC_WATCHLIST_NAME,
    "Provide read-only public profile and watchlist fixture variables",
  );
  const username = process.env.E2E_PUBLIC_USERNAME!;
  await page.goto(`/users/${encodeURIComponent(username)}`);
  await expect(page.getByRole("region", { name: "Member profile" })).toBeVisible();
  await page
    .getByRole("navigation", { name: "Public profile sections" })
    .getByRole("button", { name: "Public watchlists", exact: true })
    .click();
  await expect(page.getByRole("heading", { name: "Public watchlists", exact: true })).toBeVisible();
  await page.goto(`/watchlists/${process.env.E2E_PUBLIC_WATCHLIST_ID}`);
  await expect(
    page.getByRole("heading", { name: process.env.E2E_PUBLIC_WATCHLIST_NAME!, exact: true }),
  ).toBeVisible();
  await expect(page.getByText("Public", { exact: true })).toBeVisible();
});
