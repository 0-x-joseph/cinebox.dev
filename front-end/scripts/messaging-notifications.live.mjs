// Explicit local integration test: creates isolated users and deletes them in finally.
import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { randomUUID } from "node:crypto";
import { chromium } from "playwright";

const container = process.env.TEST_BACKEND_CONTAINER || "backend-api-1";
const base = process.env.TEST_BASE_URL || "http://localhost:3000";
const prefix = `livecheck_${randomUUID().replaceAll("-", "").slice(0, 12)}`;
function django(code) {
  return execFileSync(
    "docker",
    ["exec", "-i", container, "python", "manage.py", "shell", "-c", code],
    { encoding: "utf8", maxBuffer: 1024 * 1024 },
  );
}
let browser;
try {
  const output = django(`
import json
from django.contrib.auth import get_user_model
from django.db import transaction
from rest_framework_simplejwt.tokens import AccessToken
from apps.chat.services import ChatService
from apps.social.services.follow import follow_user
with transaction.atomic():
    users = [get_user_model().objects.create_user(username='${prefix}_' + suffix) for suffix in ['a', 'b']]
    conversation, _ = ChatService.create_direct(users[0], users[1])
    follow_user(users[0], users[1])
    follow_user(users[1], users[0])
    print('FIXTURE:' + json.dumps({'conversation': conversation.pk, 'users': [{'username': u.username, 'token': str(AccessToken.for_user(u))} for u in users]}))
`);
  const fixture = JSON.parse(output.split("FIXTURE:")[1].trim());
  browser = await chromium.launch();
  const pages = [];
  for (const user of fixture.users) {
    const context = await browser.newContext();
    await context.addCookies([
      { name: "access-token", value: user.token, url: base, httpOnly: true, sameSite: "Lax" },
    ]);
    const page = await context.newPage();
    page.setDefaultTimeout(20000);
    await page.goto(`${base}/chat-user`);
    const peer = fixture.users.find((other) => other.username !== user.username);
    await page.getByRole("button", { name: new RegExp(peer.username) }).click();
    pages.push(page);
  }
  for (const [index, page] of pages.entries()) {
    const peer = fixture.users[1 - index];
    const body = `Isolated delivery check ${index} ${prefix}`;
    await page.getByRole("textbox", { name: `Message ${peer.username}`, exact: true }).fill(body);
    const send = page.getByRole("button", { name: "Send message", exact: true });
    await send.click();
    await pages[1 - index]
      .getByRole("log", { name: "Messages" })
      .getByText(body, { exact: true })
      .waitFor();
    await page.getByRole("log", { name: "Messages" }).getByText(body, { exact: true }).waitFor();
    await page.waitForFunction(() => !document.body.textContent.includes("Sending…"));
  }
  console.log("PASS: real bidirectional WebSocket delivery through Next.js → TLS backend");
  for (const [index, page] of pages.entries()) {
    await page.getByRole("button", { name: "Open notifications, 1 unread", exact: true }).click();
    const inbox = page.getByRole("list", { name: "Inbox", exact: true });
    await inbox
      .getByText(`${fixture.users[1 - index].username} followed you.`, { exact: true })
      .waitFor();
    if (index === 0) await inbox.getByRole("button").click();
    else await page.getByRole("button", { name: "Mark all as read", exact: true }).click();
    await page.getByRole("button", { name: "Open notifications", exact: true }).waitFor();
    const result = await page.evaluate(async () =>
      (await fetch("/backend/api/v1/notifications/unread-count/")).json(),
    );
    assert.equal(result.data.unread_count, 0);
    await page.reload();
    await page.getByRole("button", { name: "Open notifications", exact: true }).click();
    await page.getByRole("list", { name: "Inbox", exact: true }).getByRole("button").waitFor();
    assert.equal(
      await page
        .getByRole("list", { name: "Inbox", exact: true })
        .getByText("Unread", { exact: true })
        .count(),
      0,
    );
  }
  console.log(
    "PASS: real follow notifications, unread counts, individual/read-all writes and persistence after reload",
  );
} finally {
  await browser?.close();
  django(`
from django.contrib.auth import get_user_model
from apps.chat.models import Conversation
users = get_user_model().objects.filter(username__in=['${prefix}_a', '${prefix}_b'])
Conversation.objects.filter(created_by__in=users).delete()
users.delete()
`);
  console.log("Removed isolated integration test accounts and conversations.");
}
