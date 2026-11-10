import { test, expect, member, publicMember, collection } from "../support/mock-api";

test("homepage and public navigation, including the mobile search", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByRole("button", { name: "Get Started", exact: true })).toBeVisible();
  const navigation = page.getByRole("navigation", { name: "App navigation" });
  await navigation.getByRole("link", { name: "Discover", exact: true }).click();
  await expect(page).toHaveURL(/\/discover$/);
  await page.getByRole("button", { name: "Open search" }).click();
  await page.getByRole("textbox", { name: "Search movies and TV", exact: true }).fill("Fight Club");
  await page.getByRole("search").getByRole("button", { name: "Search", exact: true }).click();
  await expect(page).toHaveURL(/\/discover\?q=Fight%20Club$/);
  await page.getByRole("link", { name: "CineBox home" }).click();
  await expect(page).toHaveURL(/\/$/);
  await expect(page.getByRole("button", { name: "Get Started", exact: true })).toBeVisible();
  await expect
    .poll(() => page.evaluate(() => document.documentElement.scrollWidth <= innerWidth))
    .toBe(true);
});

for (const path of ["/profile", "/chat-user", "/home"]) {
  test(`guest is sent to login from ${path}`, async ({ page }) => {
    await page.goto(path);
    await expect(page).toHaveURL(new RegExp(`/login\\?next=${encodeURIComponent(path)}$`));
    await expect(page.getByRole("heading", { name: "Welcome back" })).toBeVisible();
  });
}

test("movie details and guest save / discussion actions", async ({ page }) => {
  await page.goto("/media/movie/550");
  await expect(
    page.getByRole("heading", { name: "Fight Club", exact: true }).first(),
  ).toBeVisible();
  await expect(page.getByRole("link", { name: "Join the conversation" })).toHaveAttribute(
    "href",
    "/login?next=%2Fmedia%2Fmovie%2F550",
  );
  await page.getByRole("button", { name: "Save Fight Club", exact: true }).click();
  await expect(
    page.getByRole("dialog").getByRole("link", { name: "Sign in to continue" }),
  ).toHaveAttribute("href", "/login?next=%2Fmedia%2Fmovie%2F550");
});

test("create, edit, reply and delete without tombstones; feedback expires", async ({
  page,
  api,
}) => {
  api.signedIn = true;
  await page.goto("/media/movie/550");
  const composer = page.getByRole("form", { name: "Start a discussion" });
  await composer
    .getByLabel("Your post", { exact: true })
    .fill("E2E original take\nA test discussion.");
  await composer.getByRole("button", { name: "Post", exact: true }).click();
  const post = page.getByRole("article", { name: "E2E original take", exact: true });
  await expect(post).toBeVisible();
  const toast = page.getByRole("status").filter({ hasText: "Your discussion is live." });
  await expect(toast).toBeVisible();
  const box = await toast.boundingBox();
  expect(box!.y).toBeLessThan(40);
  expect(box!.x + box!.width).toBeGreaterThan(page.viewportSize()!.width - 40);
  await expect(toast).toBeHidden({ timeout: 4500 });
  await post.getByRole("button", { name: "Post options" }).click();
  await page.getByRole("menuitem", { name: "Edit post" }).click();
  await expect(page.getByRole("menu")).toHaveCount(0);
  await post.getByLabel("Your post", { exact: true }).fill("E2E edited take\nUpdated discussion.");
  await post.getByRole("button", { name: "Save changes" }).click();
  const edited = page.getByRole("article", { name: "E2E edited take", exact: true });
  await expect(edited).toBeVisible();
  await edited.getByRole("button", { name: "Reply", exact: true }).click();
  await edited.getByLabel("Your reply", { exact: true }).fill("E2E reply");
  await edited
    .getByRole("form", { name: "Write a reply" })
    .getByRole("button", { name: "Reply", exact: true })
    .click();
  const reply = page.getByRole("article", { name: `Reply by ${member.username}`, exact: true });
  await expect(reply).toContainText("E2E reply");
  for (const item of [reply, edited]) {
    await item.getByRole("button", { name: "Post options" }).click();
    await page.getByRole("menuitem", { name: "Delete post" }).click();
    await expect(page.getByRole("menu")).toHaveCount(0);
    await item.getByRole("button", { name: "Delete permanently" }).click();
    await expect(item).toHaveCount(0);
  }
  await page.reload();
  await expect(page.getByText("The first take is yours.")).toBeVisible();
  await expect(page.getByRole("article", { name: "Deleted post" })).toHaveCount(0);
});

test("public profile and public collections use public listing endpoints", async ({
  page,
  api,
}) => {
  api.signedIn = true;
  await page.goto(`/users/${publicMember.username}`);
  await expect(
    page.getByRole("heading", { name: publicMember.display_name, exact: true }),
  ).toBeVisible();
  await page
    .getByRole("navigation", { name: "Public profile sections" })
    .getByRole("button", { name: "Public watchlists", exact: true })
    .click();
  await expect(
    page.getByRole("link").filter({ has: page.getByRole("heading", { name: collection.name }) }),
  ).toHaveAttribute("href", "/watchlists/71");
});

test("guests can open shared public watchlist links", async ({ page }) => {
  await page.goto("/watchlists/71");
  await expect(page).toHaveURL(/\/watchlists\/71$/);
  await expect(page.getByRole("heading", { name: collection.name, exact: true })).toBeVisible();
  await expect(page.getByRole("button", { name: "Edit list", exact: true })).toHaveCount(0);
});

test("create a watchlist, add and remove a movie, and reload each change", async ({
  page,
  api,
}) => {
  api.signedIn = true;
  const name = "E2E disposable collection";
  await page.goto("/watchlists");
  await page.getByRole("button", { name: "New watchlist", exact: true }).click();
  await page.getByRole("dialog").getByLabel("List name").fill(name);
  await page
    .getByRole("dialog")
    .getByRole("button", { name: "Create watchlist", exact: true })
    .click();
  await page
    .getByRole("link")
    .filter({ has: page.getByRole("heading", { name, exact: true }) })
    .click();
  await expect(page.getByRole("heading", { name, exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Add titles", exact: true }).click();
  const dialog = page.getByRole("dialog", { name: "Find your next great watch" });
  await dialog.getByLabel("Search movies and series").fill("Fight Club");
  await dialog.getByRole("button", { name: "Find titles" }).click();
  await dialog.getByLabel("Status for new titles").selectOption("watching");
  await dialog.getByRole("button", { name: "Add Fight Club", exact: true }).click();
  await expect(
    dialog.getByRole("button", { name: "Added Fight Club", exact: true }),
  ).toBeDisabled();
  await dialog.getByRole("button", { name: "Done", exact: true }).click();
  await page.reload();
  const item = page
    .getByRole("article")
    .filter({ has: page.getByRole("heading", { name: "Fight Club", exact: true }) });
  await expect(item).toBeVisible();
  await expect(item.getByLabel("Watch status for Fight Club")).toHaveValue("watching");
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
  await page.getByRole("button", { name: "Delete list", exact: true }).click();
  await page
    .getByRole("dialog")
    .getByRole("button", { name: "Delete watchlist", exact: true })
    .click();
  await expect(page).toHaveURL(/\/watchlists$/);
  await expect(
    page.getByRole("heading", { name: "Every collection starts with one film." }),
  ).toBeVisible();
});

test("guests browse public profiles without protected social requests", async ({ page, api }) => {
  await page.goto(`/users/${publicMember.username}`);
  await expect(page.getByRole("heading", { name: publicMember.display_name })).toBeVisible();
  await expect(page.getByRole("link", { name: /E2E public collection/ })).toBeVisible();
  await expect(page.getByText("No comments yet.")).toBeVisible();
  await expect(page.getByRole("link", { name: "Sign in to follow" })).toHaveAttribute(
    "href",
    `/login?next=%2Fusers%2F${publicMember.username}`,
  );
  await expect(
    page.getByRole("link", { name: "Sign in to view followers", exact: true }).first(),
  ).toContainText("7");
  expect(api.requests.filter((path) => /social\/|blocks\//.test(path))).toEqual([]);
});

for (const status of [401, 404]) {
  test(`guest profile response ${status} preserves access state`, async ({ page, api }) => {
    await page.route(`**/backend/api/v1/users/${publicMember.username}`, (route) =>
      route.fulfill({ status, json: { detail: "Unavailable" } }),
    );
    await page.goto(`/users/${publicMember.username}`);
    if (status === 404) {
      await expect(page.getByRole("heading", { name: "Profile not found." })).toBeVisible();
    } else {
      await expect(page.getByRole("main").getByRole("link", { name: /Sign in/ })).toHaveAttribute(
        "href",
        `/login?next=%2Fusers%2F${publicMember.username}`,
      );
      await expect(page.getByText(/session expired/i)).toHaveCount(0);
    }
    expect(
      api.requests.filter((path) => /social\/|blocks\/|watchlist\/user\/|posts\/user\//.test(path)),
    ).toEqual([]);
  });
}

test("public content loads while authenticated block status is pending", async ({ page, api }) => {
  api.signedIn = true;
  let release!: () => void;
  const gate = new Promise<void>((resolve) => {
    release = resolve;
  });
  await page.route(/\/social\/blocks\/[^/]+\/status\/?$/, async (route) => {
    await gate;
    await route.fulfill({
      json: { data: { is_blocked: true, has_blocked: true, is_blocked_by: false } },
    });
  });
  await page.goto(`/users/${publicMember.username}`);
  try {
    await expect(page.getByRole("link", { name: /E2E public collection/ })).toBeVisible();
  } finally {
    release();
  }
  await expect(
    page.getByText("This member’s activity is unavailable while blocked."),
  ).toBeVisible();
  await expect(page.getByRole("link", { name: /E2E public collection/ })).toHaveCount(0);
});

test("expired session stops notification requests and hides the signed-in controls", async ({
  page,
  api,
}) => {
  api.signedIn = true;
  await page.goto("/media/movie/550");
  await expect(page.getByRole("button", { name: "Open notifications", exact: true })).toBeVisible();
  await expect
    .poll(() => api.requests.filter((path) => path.includes("notifications/unread-count")).length)
    .toBeGreaterThan(0);
  const before = api.requests.filter((path) => path.includes("notifications/unread-count")).length;
  api.signedIn = false;
  await page.evaluate(() => window.dispatchEvent(new Event("focus")));
  await expect(page.getByRole("button", { name: "Open notifications", exact: true })).toHaveCount(
    0,
  );
  expect(api.requests.filter((path) => path.includes("notifications/unread-count"))).toHaveLength(
    before,
  );
});

test("For You loads its featured poster eagerly without hydration or image warnings", async ({
  page,
  api,
}) => {
  api.signedIn = true;
  const warnings: string[] = [];
  page.on("console", (message) => {
    if (
      ["warning", "error"].includes(message.type()) &&
      /hydrat|Largest Contentful Paint|Image with src/.test(message.text())
    )
      warnings.push(message.text());
  });
  page.on("pageerror", (error) => warnings.push(error.message));
  await page.route("**/media-image/**/e2e-poster.svg", (route) =>
    route.fulfill({
      contentType: "image/svg+xml",
      body: '<svg xmlns="http://www.w3.org/2000/svg" width="400" height="600"><rect width="400" height="600" fill="#124f40"/></svg>',
    }),
  );
  await page.goto("/for-you");
  const images = page.locator('img[src*="e2e-poster.svg"]');
  await expect(images.first()).toBeVisible();
  await expect
    .poll(() =>
      images.evaluateAll((elements) =>
        elements.every((image) => image.getAttribute("loading") === "eager"),
      ),
    )
    .toBe(true);
  await page.getByRole("link", { name: "CineBox home" }).click();
  await expect(page.getByRole("button", { name: "Enter CineBox", exact: true })).toBeVisible();
  expect(warnings).toEqual([]);
});

test("an unrated movie shows the empty rating form without a failed lookup", async ({
  page,
  api,
}) => {
  api.signedIn = true;
  const errors: string[] = [];
  page.on("console", (message) => {
    if (message.type() === "error") errors.push(message.text());
  });
  page.on("pageerror", (error) => errors.push(error.message));
  const ratingResponse = page.waitForResponse((response) =>
    new URL(response.url()).pathname.endsWith("/my-rate/"),
  );
  await page.goto("/media/movie/550");
  expect((await ratingResponse).status()).toBe(204);
  const rating = page.getByRole("region", { name: "Your rating", exact: true });
  await expect(rating.getByText("You haven’t rated this title yet.")).toBeVisible();
  await expect(rating.getByRole("button", { name: "Save rating", exact: true })).toBeEnabled();
  expect(errors).toEqual([]);
});
