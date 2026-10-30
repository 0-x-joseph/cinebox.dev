import assert from "node:assert/strict";
import { chromium } from "playwright";
const browser = await chromium.launch();
try {
  const context = await browser.newContext();
  const base = process.env.TEST_BASE_URL || "http://localhost:3000";
  await context.addCookies([{ name: "csrftoken", value: "test-csrf", url: base }]);
  const me = { id: "user-1", username: "alex" },
    other = { id: "user-2", username: "sarah" },
    third = { id: "user-3", username: "jules" };
  let conversations = [
    { id: 1, kind: "direct", name: "", members: [me, other], last_message: null, unread_count: 2 },
  ];
  let messages = [
    {
      id: 1,
      conversation: 1,
      sender: other.id,
      sender_username: other.username,
      body: "Have you seen Arrival?",
      created_at: new Date().toISOString(),
    },
  ];
  const page = await context.newPage(),
    errors = [];
  page.on("pageerror", (e) => errors.push(e.message));
  await context.route("**/backend/api/v1/**", async (route) => {
    const url = new URL(route.request().url()),
      path = url.pathname;
    const send = (data) => route.fulfill({ json: { success: true, data } });
    if (path.includes("users/me")) return send(me);
    if (path.includes("/users/"))
      return send({
        ...(path.includes("jules") ? third : other),
        display_name: path.includes("jules") ? "Jules" : "Sarah",
        bio: "Always up for a good film.",
        avatar: null,
      });
    if (path.endsWith("/conversations/"))
      return send({ count: conversations.length, results: conversations });
    if (path.includes("/messages/"))
      return send({ count: messages.length, results: [...messages].reverse() });
    if (path.includes("/presence/"))
      return send({ results: [{ user_id: other.id, online: true }] });
    if (path.endsWith("/direct/") || path.endsWith("/group/")) {
      assert.equal(route.request().headers()["x-csrftoken"], "test-csrf");
      const body = route.request().postDataJSON(),
        group = path.endsWith("/group/");
      const c = {
        id: 2,
        kind: group ? "group" : "direct",
        name: body.name || "",
        members: [me, third],
        last_message: null,
        unread_count: 0,
      };
      if (group) assert.deepEqual(body, { name: "Friday film club", member_ids: [third.id] });
      conversations = [c, ...conversations];
      messages = [];
      return send(c);
    }
    return send([]);
  });
  await page.routeWebSocket("**/ws/**", (ws) => {
    ws.onMessage((raw) => {
      const frame = JSON.parse(raw);
      if (frame.action === "send") {
        const message = {
          id: 2,
          conversation: 1,
          sender: me.id,
          sender_username: me.username,
          body: frame.body,
          created_at: new Date().toISOString(),
        };
        messages.push(message);
        const echo = JSON.stringify({
          type: "message",
          message,
          client_msg_id: frame.client_msg_id,
        });
        ws.send(echo);
        ws.send(echo);
      }
    });
  });
  await page.goto(`${base}/chat-user`);
  await page.getByRole("button", { name: /sarah/ }).click();
  await page.getByText("Have you seen Arrival?", { exact: true }).waitFor();
  await page.getByText("Online now", { exact: true }).first().waitFor();
  await page
    .getByRole("textbox", { name: "Message sarah" })
    .fill("Yes, the ending was incredible.");
  await page.getByRole("button", { name: "Send message", exact: true }).click();
  await page.getByText("Yes, the ending was incredible.", { exact: true }).last().waitFor();
  assert.equal(messages.length, 2);
  assert.equal(
    await page
      .getByRole("log", { name: "Messages" })
      .getByText("Yes, the ending was incredible.", { exact: true })
      .count(),
    1,
    "Duplicate echoes must not duplicate messages",
  );
  await page.screenshot({ path: "/tmp/messaging-conversation.png" });
  assert.equal(await page.getByText("Sending…", { exact: true }).count(), 0);
  await page.getByRole("button", { name: "New conversation", exact: true }).click();
  await page.getByRole("button", { name: "Create a group", exact: true }).click();
  await page.getByLabel("Group name").fill("Friday film club");
  await page.getByPlaceholder("@username").fill("jules");
  await page.getByRole("button", { name: "Find member", exact: true }).click();
  await page.getByRole("button", { name: "Create group", exact: true }).click();
  await page.getByRole("heading", { name: "Friday film club", exact: true }).first().waitFor();
  for (const width of [390, 320, 1440]) {
    await page.setViewportSize({ width, height: 900 });
    assert(
      await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth),
      `overflow at ${width}`,
    );
  }
  await page.setViewportSize({ width: 390, height: 844 });
  await page.getByRole("button", { name: "Conversation details", exact: true }).click();
  await page.getByRole("button", { name: "Close details", exact: true }).click();
  await page.getByRole("button", { name: "Back to conversations", exact: true }).click();
  await page.getByRole("button", { name: /sarah/ }).click();
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.screenshot({ path: "/tmp/messaging.png" });
  assert.deepEqual(errors, []);
  console.log(
    "PASS: direct inbox, presence, socket echo, group creation, member lookup, responsive views and details",
  );
} finally {
  await browser.close();
}
