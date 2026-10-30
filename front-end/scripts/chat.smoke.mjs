// TEST_BASE_URL=http://localhost:3002 node scripts/chat.smoke.mjs
import assert from "node:assert/strict";
import { chromium } from "playwright";
const browser = await chromium.launch({ headless: true });
const base = process.env.TEST_BASE_URL || "http://localhost:3000";
try {
  const context = await browser.newContext();
  await context.addCookies([{ name: "csrftoken", value: "test-csrf", url: base }]);
  await context.addInitScript(() => {
    const key = "cinebox:chat:v1:42";
    if (!localStorage.getItem(key))
      localStorage.setItem(
        key,
        JSON.stringify([
          {
            id: "old-conversation",
            serverId: "old-conversation",
            title: "Old chat",
            messages: [
              { id: "old-user", role: "user", content: "Old chat" },
              { id: "old-assistant", role: "assistant", content: "A saved answer" },
            ],
          },
        ]),
      );
  });
  const requests = [];
  let fail = false,
    refreshes = 0,
    expired = false,
    signedOut = false;
  await context.route("**/backend/api/v1/**", async (route) => {
    const request = route.request(),
      path = new URL(request.url()).pathname;
    if (path.includes("/ai/"))
      assert.equal(
        path,
        "/backend/api/v1/ai/chat/",
        "Chat must not call export or other AI endpoints",
      );
    const send = (data) => route.fulfill({ json: { success: true, data } });
    if (signedOut) return route.fulfill({ status: 401, json: {} });
    if (path.includes("/auth/token/refresh")) {
      refreshes++;
      expired = false;
      return send({});
    }
    if (path.endsWith("/ai/chat/")) {
      if (expired) return route.fulfill({ status: 401, json: { detail: "Expired" } });
      requests.push(request.postDataJSON());
      assert.equal(request.headers().authorization, undefined);
      assert.equal(request.headers()["x-csrftoken"], "test-csrf");
      assert.equal(request.headers().accept, "text/event-stream, application/json");
      if (fail) return route.fulfill({ status: 429, json: { detail: "Rate limited" } });
      await new Promise((resolve) => setTimeout(resolve, 650));
      return route.fulfill({
        contentType: "text/event-stream",
        body: 'event: conversation_id\ndata: {"conversation_id":"conversation-1"}\n\nevent: sources\ndata: [{"tmdb_id":27205,"content_type":"movie","title":"Inception"}]\n\nevent: message\ndata: {"token":"Try Inception. "}\n\nevent: message\ndata: {"token":"It explores dreams."}\n\n',
      });
    }
    if (path.includes("/users/me")) return send({ id: 42, username: "tester" });
    return send([]);
  });
  const page = await context.newPage();
  const errors = [];
  page.on("pageerror", (error) => errors.push(error.message));
  await page.goto(`${base}/watchlists`);
  await page.getByRole("button", { name: "Open CineBox AI" }).click();
  await page.getByRole("textbox", { name: "Message CineBox AI" }).waitFor();
  expired = true;
  await page.getByRole("textbox", { name: "Message CineBox AI" }).fill("Recommend a dream movie");
  await page.getByRole("button", { name: "Send message" }).click();
  await page.getByRole("link", { name: "Expand chat" }).click();
  await page.waitForURL("**/chat");
  await page.getByText("Try Inception. It explores dreams.", { exact: true }).waitFor();
  assert.equal(refreshes, 1);
  assert.deepEqual(requests[0], { message: "Recommend a dream movie" });
  assert.equal(
    await page.getByRole("link", { name: "Inception", exact: true }).getAttribute("href"),
    "/media/movie/27205",
  );
  await page.getByRole("textbox", { name: "Message CineBox AI" }).fill("Anything else?");
  await page.getByRole("button", { name: "Send message" }).click();
  await page.getByRole("button", { name: "Stop response" }).waitFor({ state: "hidden" });
  assert.equal(requests[1].conversation_id, "conversation-1");
  await page
    .getByRole("navigation", { name: "Chat history" })
    .getByRole("button", { name: "Old chat" })
    .click();
  await page.getByText("A saved answer", { exact: true }).waitFor();
  await page.reload();
  await page
    .getByRole("navigation", { name: "Chat history" })
    .getByRole("button", { name: "Recommend a dream movie" })
    .click();
  assert.equal(
    await page.getByText("Try Inception. It explores dreams.", { exact: true }).count(),
    2,
  );
  fail = true;
  await page.getByRole("textbox", { name: "Message CineBox AI" }).fill("Retry prompt");
  await page.getByRole("button", { name: "Send message" }).click();
  await page.getByRole("alert").filter({ hasText: "You’ve sent several messages" }).waitFor();
  assert.equal(
    await page.getByRole("textbox", { name: "Message CineBox AI" }).inputValue(),
    "Retry prompt",
  );
  fail = false;
  await page.getByRole("button", { name: "Send message" }).click();
  await page.getByRole("button", { name: "Stop response" }).click();
  await page.getByText("Response stopped.", { exact: true }).waitFor();
  for (const width of [320, 390, 768, 1440]) {
    await page.setViewportSize({ width, height: 900 });
    assert(
      await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth),
      `Overflow at ${width}`,
    );
  }
  await page.setViewportSize({ width: 390, height: 844 });
  await page.getByRole("button", { name: "Toggle conversation history" }).click();
  await page
    .getByRole("navigation", { name: "Chat history" })
    .getByRole("button", { name: "Old chat" })
    .click();
  await page.getByText("A saved answer", { exact: true }).waitFor();
  signedOut = true;
  await page.evaluate(() => window.dispatchEvent(new Event("auth-session-changed")));
  await page.getByRole("link", { name: "Sign in to chat" }).waitFor();
  assert.equal(await page.getByText("A saved answer", { exact: true }).count(), 0);
  assert.deepEqual(errors, []);
  console.log(
    "PASS: widget expansion, auth refresh, SSE replies and citations, conversation continuation, history and reload, errors, cancellation, responsive layout, and sign-out isolation",
  );
} finally {
  await browser.close();
}
