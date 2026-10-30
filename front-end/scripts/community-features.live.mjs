// Local Docker integration: all writes belong to temporary accounts and media.
import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { randomUUID, randomInt } from "node:crypto";
import { chromium } from "playwright";
const prefix = `communitycheck_${randomUUID().replaceAll("-", "").slice(0, 12)}`;
const tmdb = randomInt(800000000, 999999998);
const base = process.env.TEST_BASE_URL || "http://localhost:3000";
const container = process.env.TEST_BACKEND_CONTAINER || "backend-api-1";
function django(code) {
  return execFileSync(
    "docker",
    ["exec", "-i", container, "python", "manage.py", "shell", "-c", code],
    { encoding: "utf8" },
  );
}
let browser;
try {
  const output = django(`
import json
from django.db import transaction
from django.contrib.auth import get_user_model
from rest_framework_simplejwt.tokens import AccessToken
from apps.media.models import Media
from apps.preferences.services import MediaPreferenceService
from apps.posts.services import PostService
with transaction.atomic():
    a = get_user_model().objects.create_user(username='${prefix}_a', password='Local-Test-Initial-793!')
    b = get_user_model().objects.create_user(username='${prefix}_b')
    titles = [Media.objects.create(tmdb_id=${tmdb}+i, media_type='movie', title='${prefix} title ' + str(i)) for i in range(2)]
    for media in titles:
        MediaPreferenceService.set_rate(a, media, 4)
    PostService.create_post(a, titles[0], title='${prefix} review', body='Isolated community integration test.')
    print('FIXTURE:' + json.dumps({'token': str(AccessToken.for_user(a)), 'media': [m.pk for m in titles]}))
`);
  const fixture = JSON.parse(output.split("FIXTURE:")[1].trim());
  browser = await chromium.launch();
  const context = await browser.newContext({ reducedMotion: "reduce" });
  await context.addCookies([
    { name: "access-token", value: fixture.token, url: base, httpOnly: true, sameSite: "Lax" },
  ]);
  const page = await context.newPage();
  page.setDefaultTimeout(20000);
  const errors = [];
  page.on("pageerror", (e) => errors.push(e.message));
  await page.goto(`${base}/profile`);
  await page.getByRole("button", { name: "My ratings", exact: true }).click();
  await page.getByRole("spinbutton", { name: `Rating for ${prefix} title 0` }).fill("3");
  await page.getByRole("spinbutton", { name: `Rating for ${prefix} title 1` }).fill("5");
  await page.getByRole("button", { name: "Save rating changes (2)" }).click();
  await page.getByText("Your ratings were saved.", { exact: true }).waitFor();
  await page.getByText("2 titles rated · Average given: 4.0 / 5", { exact: true }).waitFor();
  await page.reload();
  await page.getByRole("button", { name: "My ratings", exact: true }).click();
  assert.equal(
    await page.getByRole("spinbutton", { name: `Rating for ${prefix} title 0` }).inputValue(),
    "3",
  );
  await page
    .getByRole("button", { name: `Remove rating for ${prefix} title 0`, exact: true })
    .click();
  await page.getByText("1 titles rated · Average given: 5.0 / 5", { exact: true }).waitFor();
  const stats = await page.evaluate(
    async (id) => (await fetch(`/backend/api/v1/preferences/media/${id}/stats/`)).json(),
    fixture.media[1],
  );
  assert.equal(stats.data.average, 5);
  assert.equal(stats.data.count, 1);
  const top = await page.evaluate(async () =>
    (await fetch("/backend/api/v1/preferences/media/top-rated/?min_votes=1&limit=12")).json(),
  );
  assert(Array.isArray(top.data));
  await page.getByRole("button", { name: "My posts", exact: true }).click();
  await page.getByRole("heading", { name: `${prefix} review`, exact: true }).waitFor();
  for (const width of [320, 390, 1440]) {
    await page.setViewportSize({ width, height: 1000 });
    assert(
      await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth),
      `Profile overflow at ${width}`,
    );
  }
  console.log(
    "PASS: live ratings history, bulk save, reload, removal, summary, community statistics, top-rated API, and My posts",
  );
  await page.goto(`${base}/users/${prefix}_b`);
  await page.getByRole("button", { name: `Block @${prefix}_b`, exact: true }).click();
  await page.getByRole("button", { name: "Confirm block" }).click();
  await page.getByText("You have blocked this member.").waitFor();
  assert(await page.getByRole("button", { name: `Follow @${prefix}_b`, exact: true }).isDisabled());
  await page.goto(`${base}/profile`);
  await page.getByRole("button", { name: "Blocked users", exact: true }).click();
  await page.getByRole("button", { name: `Unblock @${prefix}_b`, exact: true }).click();
  await page.getByText("You haven’t blocked anyone.").waitFor();
  await page.getByRole("button", { name: "Account security", exact: true }).click();
  await page.getByLabel("Current password", { exact: true }).fill("Local-Test-Initial-793!");
  await page.getByLabel("New password", { exact: true }).fill("Local-Test-Replaced-846!");
  await page.getByLabel("Confirm new password", { exact: true }).fill("Local-Test-Replaced-846!");
  await page.getByRole("button", { name: "Change password", exact: true }).click();
  await page.getByText("Your password has been changed.").waitFor();
  const passwordCheck = django(`
from django.contrib.auth import get_user_model
assert get_user_model().objects.get(username='${prefix}_a').check_password('Local-Test-Replaced-846!')
print('PASSWORD_OK')
`);
  assert(passwordCheck.includes("PASSWORD_OK"));
  assert.deepEqual(errors, []);
  console.log(
    "PASS: live block/status/list/unblock and password change through authenticated browser requests",
  );
} finally {
  await browser?.close();
  django(`
from django.contrib.auth import get_user_model
from apps.media.models import Media
get_user_model().objects.filter(username__in=['${prefix}_a', '${prefix}_b']).delete()
Media.objects.filter(tmdb_id__in=[${tmdb}, ${tmdb + 1}], title__startswith='${prefix}').delete()
`);
  console.log("Removed temporary accounts, media, posts, ratings and blocks.");
}
