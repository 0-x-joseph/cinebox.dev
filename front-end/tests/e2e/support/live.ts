import { randomUUID } from "node:crypto";
import { test as base, expect, type Page, type APIResponse } from "@playwright/test";

export const liveEnabled = process.env.E2E_REAL_BACKEND === "1";
export const credentialsReady = !!(process.env.E2E_USERNAME && process.env.E2E_PASSWORD);
export const movieId = process.env.E2E_MOVIE_ID || "550";
export const movieTitle = process.env.E2E_MOVIE_TITLE || "Fight Club";
if (!/^\d+$/.test(movieId)) throw new Error("E2E_MOVIE_ID must be a TMDB numeric movie ID");

export async function login(page: Page, next = "/watchlists") {
  await page.goto(`/login?next=${encodeURIComponent(next)}`);
  await page.getByLabel("Username", { exact: true }).fill(process.env.E2E_USERNAME!);
  await page.getByLabel("Password", { exact: true }).fill(process.env.E2E_PASSWORD!);
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  await expect(page).toHaveURL((url) => url.pathname === next);
  const response = await page.request.get("/backend/api/v1/users/me/");
  expect(response.ok(), "Login must establish a real backend session").toBe(true);
  const payload = await response.json();
  expect((payload.data ?? payload).username).toBe(process.env.E2E_USERNAME);
}

export async function dataOf(response: APIResponse) {
  expect(response.ok(), `API response ${response.status()} from ${response.url()}`).toBe(true);
  const payload = await response.json();
  return payload.data ?? payload;
}

export async function apiWrite(page: Page, path: string, method: string, data?: unknown) {
  const cookies = await page.context().cookies(page.url());
  const csrf = cookies.find((cookie) => cookie.name === "csrftoken")?.value;
  expect(csrf, "Login must provide a CSRF cookie").toBeTruthy();
  return page.request.fetch(`/backend/api/v1/${path.replace(/\/$/, "")}/`, {
    method,
    data,
    headers: {
      "X-CSRFToken": decodeURIComponent(csrf!),
      Origin: new URL(page.url()).origin,
      Referer: page.url(),
    },
  });
}

type Owned = { kind: "watchlist" | "post"; id: number };
type Fixtures = { signedIn: void; owned: { prefix: string; records: Owned[] } };
export const test = base.extend<Fixtures>({
  signedIn: async ({ page }, runFixture) => {
    base.skip(
      !liveEnabled,
      "Set E2E_REAL_BACKEND=1 and start the backend to run real integrations",
    );
    base.skip(
      !credentialsReady,
      "E2E_USERNAME and E2E_PASSWORD must identify a dedicated test account",
    );
    await login(page);
    await runFixture();
  },
  owned: async ({ page, signedIn }, runFixture) => {
    void signedIn;
    const prefix = `e2e-${randomUUID()}`;
    const records: Owned[] = [];
    // Register successful UI-created posts immediately, even if a later UI assertion fails.
    const pending = new Set<Promise<void>>();
    const capture = (response: import("@playwright/test").Response) => {
      const request = response.request();
      if (
        request.method() !== "POST" ||
        !/\/posts\/?$/.test(new URL(response.url()).pathname) ||
        !response.ok()
      )
        return;
      const fields = request.postDataJSON();
      if (!fields.title?.startsWith(prefix)) return;
      const task = response.json().then((payload) => {
        const post = payload.data ?? payload;
        if (!Number.isSafeInteger(post.id) || post.author_username !== process.env.E2E_USERNAME)
          throw new Error("Cannot establish ownership of created post");
        records.push({ kind: "post", id: post.id });
      });
      pending.add(task);
      void task.catch(() => {
        /* Report capture errors alongside cleanup results below. */
      });
    };
    page.on("response", capture);
    try {
      await runFixture({ prefix, records });
    } finally {
      page.off("response", capture);
      const failures: string[] = [];
      for (const result of await Promise.allSettled(pending))
        if (result.status === "rejected") failures.push(String(result.reason));
      for (const record of records.reverse()) {
        try {
          // IDs only come from this test's successful creation responses, never from a user's existing records.
          const path =
            record.kind === "post" ? `posts/${record.id}/delete` : `watchlist/${record.id}`;
          const response = await apiWrite(page, path, "DELETE");
          if (!response.ok() && response.status() !== 404 && response.status() !== 410)
            failures.push(`${record.kind} ${record.id}: HTTP ${response.status()}`);
        } catch (error) {
          failures.push(`${record.kind} ${record.id}: ${String(error)}`);
        }
      }
      expect(
        failures,
        `Cleanup failed for this run (${prefix}); remove only the reported test-created IDs`,
      ).toEqual([]);
    }
  },
});
export { expect };
