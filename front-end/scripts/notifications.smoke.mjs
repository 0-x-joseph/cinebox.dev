import assert from "node:assert/strict";
import { chromium } from "playwright";

const browser = await chromium.launch();
const base = process.env.TEST_BASE_URL || "http://localhost:3000";
try {
  const context = await browser.newContext();
  await context.addCookies([{ name: "csrftoken", value: "test-csrf", url: base }]);
  let failRead = true;
  let empty = false;
  const items = [1, 2, 3].map((id) => ({
    id,
    event_type: "liked_post",
    actor: { username: `friend${id}`, display_name: `Friend ${id}` },
    subject: { kind: "post", available: true, title: `Film discussion ${id}` },
    read: false,
    timestamp: "2026-10-14T10:00:00Z",
  }));
  await context.route("**/backend/api/v1/**", async (route) => {
    const url = new URL(route.request().url());
    if (url.pathname.endsWith("/users/me/"))
      return route.fulfill({ json: { id: 42, username: "tester" } });
    if (url.pathname.includes("/notifications/")) {
      if (route.request().method() === "POST") {
        assert.equal(route.request().headers()["x-csrftoken"], "test-csrf");
        if (failRead) return route.fulfill({ status: 500, json: { detail: "Failed" } });
        if (url.pathname.endsWith("/read-all/"))
          items.forEach((item) => {
            item.read = true;
          });
        else items.find((item) => url.pathname.endsWith(`/${item.id}/read/`)).read = true;
        return route.fulfill({ json: { success: true, data: { read: true, updated: 3 } } });
      }
      if (url.pathname.endsWith("/unread-count/"))
        return route.fulfill({
          json: {
            success: true,
            data: { unread_count: empty ? 0 : items.filter((item) => !item.read).length },
          },
        });
      return route.fulfill({
        json: {
          success: true,
          data: empty
            ? []
            : url.searchParams.get("page") === "2"
              ? items.slice(2)
              : items.slice(0, 2),
          meta: {
            pagination: {
              next:
                !empty && url.searchParams.get("page") !== "2"
                  ? `${base}/api/v1/notifications/?page=2`
                  : null,
            },
          },
        },
      });
    }
    return route.fulfill({ json: { data: [], results: [] } });
  });
  const page = await context.newPage();
  await page.goto(`${base}/discover`);
  const bell = page.getByRole("button", { name: /Open notifications/ });
  await page.getByRole("button", { name: "Open notifications, 3 unread", exact: true }).waitFor();
  await bell.click();
  const inbox = page.getByRole("list", { name: "Inbox", exact: true });
  await inbox.getByRole("button").first().waitFor();
  await page.getByRole("button", { name: "Load more", exact: true }).click();
  await inbox.getByRole("button").nth(2).waitFor();
  await inbox.getByRole("button").first().click();
  await page.getByRole("alert").filter({ hasText: "Couldn’t update notifications" }).waitFor();
  assert.equal(await inbox.getByText("Unread", { exact: true }).count(), 3);
  failRead = false;
  await inbox.getByRole("button").first().click();
  await page.getByRole("button", { name: "Open notifications, 2 unread", exact: true }).waitFor();
  await page.getByRole("button", { name: "Mark all as read", exact: true }).click();
  await page.getByRole("button", { name: "Open notifications", exact: true }).waitFor();
  assert.equal(await inbox.getByText("Unread", { exact: true }).count(), 0);
  for (const width of [320, 390, 1440]) {
    await page.setViewportSize({ width, height: 900 });
    const bounds = await page
      .getByRole("dialog", { name: "Notifications", exact: true })
      .boundingBox();
    assert(bounds.x >= 0 && bounds.x + bounds.width <= width, `Popover overflow at ${width}`);
  }
  await page.keyboard.press("Escape");
  assert.equal(await bell.getAttribute("data-state"), "closed");
  empty = true;
  await bell.click();
  await page.getByText("You’re all caught up. No notifications yet.", { exact: true }).waitFor();
  console.log(
    "PASS: unread badge, pagination, CSRF, failed read preservation, individual/all read, responsive popover, Escape, empty inbox",
  );
} finally {
  await browser.close();
}
