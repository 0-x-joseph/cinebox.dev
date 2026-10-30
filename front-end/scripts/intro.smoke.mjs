import assert from "node:assert/strict";
import { chromium } from "playwright";
const b = await chromium.launch();
try {
  const c = await b.newContext();
  await c.route("**/backend/api/v1/**", (r) => r.fulfill({ status: 401, json: {} }));
  const p = await c.newPage();
  await p.goto("http://localhost:3000/");
  await p.getByRole("dialog").waitFor();
  await p.getByRole("button", { name: "Skip intro" }).click();
  await p.getByRole("dialog").waitFor({ state: "detached" });
  assert.equal(await p.evaluate(() => localStorage.getItem("cinebox:intro-seen")), "1");
  await p.reload();
  await p.waitForTimeout(500);
  assert.equal(await p.getByRole("dialog").count(), 0);
  await p.evaluate(() => localStorage.removeItem("cinebox:intro-seen"));
  await p.reload();
  await p.getByRole("dialog").waitFor();
  await p.getByRole("dialog").waitFor({ state: "detached", timeout: 10000 });
  assert.equal(await p.evaluate(() => document.body.style.overflow), "");
  const r = await b.newContext({ reducedMotion: "reduce" });
  await r.route("**/backend/api/v1/**", (route) => route.fulfill({ status: 401, json: {} }));
  const page = await r.newPage();
  await page.goto("http://localhost:3000/");
  await page.waitForTimeout(500);
  assert.equal(await page.getByRole("dialog").count(), 0);
  console.log(
    "PASS: first-visit intro, skip, persistence, automatic completion and reduced motion",
  );
} finally {
  await b.close();
}
