import assert from "node:assert/strict";
import { chromium } from "playwright";
const browser = await chromium.launch();
try {
  const context = await browser.newContext({
    permissions: ["clipboard-read", "clipboard-write"],
    reducedMotion: "reduce",
  });
  const base = process.env.TEST_BASE_URL || "http://localhost:3000";
  await context.addCookies([{ name: "csrftoken", value: "test-csrf", url: base }]);
  const originalContent =
    '## Tonight’s picks\n\nA few **great films** for tonight.\n\n* **Civil War** (`movie:929590`) – **Action / Drama**: Follow a team of journalists.\n* **Human** (`movie:359364`) – A moving documentary.\n\n## More suggestions\n\n1. **First pick**\n\n1) **Second pick**\n\n1. **Third pick**\n\nEnjoy your films.\n\n1. **A separate list**\n\n<script>alert("unsafe")</script>';
  const content =
    originalContent +
    '\n\n| Title | Year | Why |\n\n| --- | --- | --- |\n\n| **Hackers** | 1995 | Coding culture |\n\n| Tron | 1982 | Digital worlds |\n\n> A quoted recommendation\n\n```js\nconst movie = "Hackers";\n```\n\n[Unsafe](javascript:alert(1))';
  await context.route("**/media-image/**", (route) =>
    route.fulfill({
      contentType: "image/svg+xml",
      body: '<svg xmlns="http://www.w3.org/2000/svg" width="96" height="144"><rect width="96" height="144" fill="teal"/></svg>',
    }),
  );
  await context.route("**/backend/api/v1/**", async (route) => {
    if (route.request().url().includes("/media/movies/"))
      return route.fulfill({
        json: {
          success: true,
          data: { tmdb_id: 929590, title: "Film", media_type: "movie", poster_path: "/poster.jpg" },
        },
      });
    if (route.request().url().includes("/ai/chat")) {
      await new Promise((resolve) => setTimeout(resolve, 1500));
      return route.fulfill({
        contentType: "text/event-stream",
        body: `event: message\ndata: ${JSON.stringify({ token: content })}\n\n`,
      });
    }
    return route.fulfill({ json: { data: { id: 42, username: "tester" } } });
  });
  const page = await context.newPage();
  await page.goto(`${base}/chat`);
  await page.getByRole("textbox", { name: "Message CineBox AI" }).fill("Find a film for tonight");
  await page.getByRole("button", { name: "Send message" }).click();
  await page.getByRole("button", { name: "Thinking" }).waitFor();
  await page.waitForFunction(() =>
    document.querySelector('button[aria-controls][aria-expanded="true"]'),
  );
  await page.getByRole("button", { name: "Thinking" }).click();
  assert.equal(
    await page.getByRole("button", { name: "Thinking" }).getAttribute("aria-expanded"),
    "false",
  );
  await page.getByRole("heading", { name: "Tonight’s picks" }).waitFor();
  const cards = page.getByLabel("Recommended titles");
  assert.equal(
    await cards.getByRole("link", { name: "Civil War", exact: true }).getAttribute("href"),
    "/media/movie/929590",
  );
  assert.equal(await cards.getByRole("link").count(), 2);
  await page.getByAltText("Civil War poster").waitFor();
  await page.waitForFunction(() => {
    const img = document.querySelector('img[alt="Civil War poster"]');
    return img?.complete && img.naturalWidth > 0;
  });
  assert.equal(await page.locator("article ul li").count(), 2);
  const orderedLists = page.locator("article ol");
  assert.equal(await orderedLists.count(), 2);
  assert.deepEqual(
    (await orderedLists.first().locator("li").allTextContents()).map((text) => text.trim()),
    ["First pick", "Second pick", "Third pick"],
  );
  assert.equal(await orderedLists.nth(1).locator("li").count(), 1);
  assert.equal(await page.locator("article script").count(), 0);
  assert.equal(await page.locator("article table").count(), 1);
  assert.equal(await page.locator("article tbody tr").count(), 2);
  assert.deepEqual(await page.locator("article th").allTextContents(), ["Title", "Year", "Why"]);
  assert.equal(await page.locator("article blockquote").count(), 1);
  assert.equal(await page.locator("article pre code").textContent(), 'const movie = "Hackers";\n');
  assert.equal(await page.locator('article a[href^="javascript:"]').count(), 0);
  await page.getByRole("button", { name: "Copy response" }).click();
  assert.equal(await page.evaluate(() => navigator.clipboard.readText()), content);
  for (const width of [320, 390, 1440]) {
    await page.setViewportSize({ width, height: 900 });
    assert(
      await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth),
      `Overflow at ${width}`,
    );
  }
  await page.screenshot({ path: "/tmp/chat-response.png", fullPage: true });
  console.log(
    "PASS: thinking toggle, formatted replies, internal movie cards, safe text, copy, reduced motion and mobile widths",
  );
} finally {
  await browser.close();
}
