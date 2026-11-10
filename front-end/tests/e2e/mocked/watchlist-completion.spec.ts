import { test, expect, collection, member, movie } from "../support/mock-api";

const title = {
  id: 1,
  media: "550_movie",
  media_title: "Fight Club",
  media_poster: null,
  status: "plan_to_watch",
};

test("guests default to Community and discovery sends window/limit without global search", async ({
  page,
  api,
}) => {
  const requests: URL[] = [];
  await page.route(/\/watchlist\/(public|trending)\/?\?/, async (route) => {
    requests.push(new URL(route.request().url()));
    await route.fulfill({ json: { data: [collection] } });
  });
  await page.goto("/watchlists");
  await expect(page.getByRole("button", { name: "Community", exact: true })).toHaveAttribute(
    "aria-pressed",
    "true",
  );
  await expect(page.getByRole("heading", { name: collection.name })).toBeVisible();
  await page.getByRole("button", { name: "Trending", exact: true }).click();
  await page.getByLabel("Trending window").selectOption("30");
  await page.getByLabel("Result limit").selectOption("100");
  await expect.poll(() => requests.at(-1)?.searchParams.get("limit")).toBe("100");
  expect(requests.at(-1)?.searchParams.get("days")).toBe("30");
  await expect(page.getByRole("heading", { name: collection.name })).toBeVisible();
  const before = requests.length;
  await page.getByLabel("Search watchlists").fill("no matching title");
  await page.getByRole("button", { name: "Search lists", exact: true }).click();
  await expect(page.getByText("No matching collections.")).toBeVisible();
  await expect(
    page.getByText("Search filters only the loaded collections, not all Community lists."),
  ).toBeVisible();
  expect(requests).toHaveLength(before);
  expect(api.requests.some((path) => path.includes("watchlist/mine"))).toBe(false);
  await page.getByRole("button", { name: "New watchlist", exact: true }).click();
  await expect(
    page.getByRole("dialog").getByRole("link", { name: "Sign in to continue" }),
  ).toBeVisible();
});

for (const scenario of [
  { role: "guest", signedIn: false, visibility: "public", allowed: true, owner: false },
  { role: "owner", signedIn: true, visibility: "private", allowed: true, owner: true },
  { role: "follower", signedIn: true, visibility: "followers_only", allowed: true, owner: false },
  { role: "stranger", signedIn: true, visibility: "followers_only", allowed: false, owner: false },
  { role: "blocked", signedIn: true, visibility: "public", allowed: false, owner: false },
  { role: "guest-private", signedIn: false, visibility: "private", allowed: false, owner: false },
]) {
  test(`${scenario.role}: shared links honor backend visibility and owner-only actions`, async ({
    page,
    api,
  }) => {
    api.signedIn = scenario.signedIn;
    await page.route(/\/watchlist\/71(?:\/items)?\/?(?:\?.*)?$/, async (route) => {
      const items = route.request().url().includes("/items");
      await route.fulfill({
        status: scenario.allowed ? 200 : 403,
        json: scenario.allowed
          ? {
              data: items
                ? { results: [title], count: 1, next: null }
                : {
                    ...collection,
                    visibility: scenario.visibility,
                    owner_username: scenario.owner ? member.username : "another-member",
                    items: [title],
                  },
            }
          : { detail: "Permission denied." },
      });
    });
    await page.goto("/watchlists/71");
    if (scenario.allowed) {
      await expect(page.getByRole("heading", { name: collection.name, exact: true })).toBeVisible();
      await expect(page.getByRole("heading", { name: "Fight Club", exact: true })).toBeVisible();
      await expect(page.getByRole("button", { name: "Edit list", exact: true })).toHaveCount(
        scenario.owner ? 1 : 0,
      );
      await expect(page.getByLabel("Watch status for Fight Club")).toHaveCount(
        scenario.owner ? 1 : 0,
      );
    } else {
      await expect(
        page.getByRole("heading", { name: "This collection is for a smaller circle." }),
      ).toBeVisible();
      await expect(page.getByRole("heading", { name: "Fight Club", exact: true })).toHaveCount(0);
    }
    await expect(page).toHaveURL(/\/watchlists\/71$/);
  });
}

test("containing collections use the backend media ID, paginate and recover from errors", async ({
  page,
}) => {
  const pages: string[] = [];
  let fail = true;
  await page.route(/\/watchlist\/by-media\/550_movie\/?\?page=\d+$/, async (route) => {
    const pageNumber = new URL(route.request().url()).searchParams.get("page")!;
    pages.push(pageNumber);
    if (fail) return route.fulfill({ status: 503, json: { detail: "Unavailable" } });
    await route.fulfill({
      json: {
        data: {
          results: pageNumber === "1" ? [collection] : [],
          count: 2,
          next: pageNumber === "1" ? "?page=2" : null,
        },
      },
    });
  });
  await page.goto("/media/movie/550");
  const section = page.getByRole("region", { name: "Watchlisted" });
  await expect(section.getByRole("button", { name: "Try again" })).toBeVisible();
  fail = false;
  await section.getByRole("button", { name: "Try again" }).click();
  await expect(section.getByRole("link", { name: /E2E public collection/ })).toHaveAttribute(
    "href",
    "/watchlists/71",
  );
  await section.getByRole("button", { name: "Next collections" }).click();
  await expect(
    section.getByText("No collections are available to you for this title yet."),
  ).toBeVisible();
  expect(pages).toEqual(["1", "1", "2"]);
});

test("item filters reuse metadata and access changes discard the loaded collection", async ({
  page,
  api,
}) => {
  api.signedIn = true;
  let details = 0;
  let denied = false;
  await page.route(/\/watchlist\/71\/?$/, async (route) => {
    details++;
    await route.fulfill({
      status: denied ? 403 : 200,
      json: denied ? { detail: "Permission denied" } : { data: { ...collection, items: [title] } },
    });
  });
  await page.route(/\/watchlist\/71\/(items|search)\/?\?/, async (route) => {
    await route.fulfill({ json: { data: { results: [title], count: 1, next: null } } });
  });
  await page.goto("/watchlists/71");
  await expect(page.getByRole("heading", { name: "Fight Club", exact: true })).toBeVisible();
  await page.getByRole("button", { name: /Want to watch/ }).click();
  await expect(page.getByRole("heading", { name: "Fight Club", exact: true })).toBeVisible();
  await page.getByLabel("Search titles in this watchlist").fill("Fight");
  await page.getByRole("button", { name: "Search titles", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Fight Club", exact: true })).toBeVisible();
  expect(details).toBe(1);
  denied = true;
  await page.evaluate(() => window.dispatchEvent(new Event("watchlists-changed")));
  await expect(page.getByText("This collection is for a smaller circle.")).toBeVisible();
  await expect(page.getByRole("heading", { name: "Fight Club", exact: true })).toHaveCount(0);
});

test("save chooser sends selected status and rechecks membership after reopening", async ({
  page,
  api,
}) => {
  api.signedIn = true;
  let saved = false;
  let status = "plan_to_watch";
  const ownList = { ...collection, id: 81, owner_username: member.username };
  await page.route(/\/watchlist\/mine\/?\?page=1$/, (route) =>
    route.fulfill({ json: { data: [ownList] } }),
  );
  await page.route(/\/watchlist\/81\/?$/, (route) =>
    route.fulfill({ json: { data: { ...ownList, items: saved ? [{ ...title, status }] : [] } } }),
  );
  await page.route(/\/watchlist\/81\/items\/add\/?$/, async (route) => {
    expect(route.request().postDataJSON().media_id).toBe(movie.id);
    status = route.request().postDataJSON().status;
    saved = true;
    await route.fulfill({ json: { data: { item: { ...title, status }, created: true } } });
  });
  await page.goto("/media/movie/550");
  await page.getByRole("button", { name: "Save Fight Club", exact: true }).click();
  let dialog = page.getByRole("dialog", { name: "Save to a watchlist" });
  await dialog.getByLabel("Status for new titles").selectOption("completed");
  await dialog.getByRole("button", { name: /E2E public collection/ }).click();
  await expect(dialog.getByRole("button", { name: /E2E public collection/ })).toHaveAttribute(
    "aria-pressed",
    "true",
  );
  expect(status).toBe("completed");
  await dialog.getByRole("button", { name: "Done", exact: true }).click();
  await page.reload();
  await page.getByRole("button", { name: "Save Fight Club", exact: true }).click();
  dialog = page.getByRole("dialog", { name: "Save to a watchlist" });
  await expect(dialog.getByRole("button", { name: /E2E public collection/ })).toHaveAttribute(
    "aria-pressed",
    "true",
  );
});

test("status changes and moves preserve authoritative state after reload", async ({
  page,
  api,
}) => {
  api.signedIn = true;
  const lists = [
    {
      ...collection,
      id: 91,
      name: "Source collection",
      owner_username: member.username,
      items: [{ ...title }],
    },
    {
      ...collection,
      id: 92,
      name: "Destination collection",
      owner_username: member.username,
      items: [] as (typeof title)[],
    },
  ];
  await page.route(/\/watchlist\//, async (route) => {
    const path = new URL(route.request().url()).pathname.replace(/\/$/, "");
    if (path.endsWith("/mine")) return route.fulfill({ json: { data: lists } });
    if (path.endsWith("/move/550_movie")) {
      expect(route.request().postDataJSON()).toEqual({
        from_watchlist_id: 91,
        to_watchlist_id: 92,
      });
      lists[1].items = lists[0].items;
      lists[0].items = [];
      return route.fulfill({ json: { data: {} } });
    }
    const match = /\/(91|92)(.*)$/.exec(path);
    if (!match) return route.fallback();
    const list = lists.find((list) => list.id === Number(match[1]))!;
    if (match[2] === "/items/550_movie/status") {
      list.items[0].status = route.request().postDataJSON().status;
      return route.fulfill({ json: { data: list.items[0] } });
    }
    return route.fulfill({
      json: {
        data:
          match[2] === "/items"
            ? { results: list.items, count: list.items.length, next: null }
            : list,
      },
    });
  });
  await page.goto("/watchlists/91");
  await page.getByLabel("Watch status for Fight Club").selectOption("completed");
  await expect.poll(() => lists[0].items[0].status).toBe("completed");
  await expect(page.getByLabel("Watch status for Fight Club")).toHaveValue("completed");
  await page.reload();
  await expect(page.getByLabel("Watch status for Fight Club")).toHaveValue("completed");
  await page.getByRole("button", { name: "Move to…", exact: true }).click();
  await page.getByLabel("Destination watchlist").selectOption("92");
  await page.getByRole("button", { name: "Move title", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Fight Club", exact: true })).toHaveCount(0);
  await page.reload();
  await expect(
    page.getByRole("heading", { name: "The opening credits start with you." }),
  ).toBeVisible();
  await page.goto("/watchlists/92");
  await expect(page.getByLabel("Watch status for Fight Club")).toHaveValue("completed");
});
