import assert from "node:assert/strict";
import { chromium } from "playwright";
const base = process.env.TEST_BASE_URL || "http://localhost:3000";
const share = { count: 0, percentage: 0 };
const empty = {
  user_id: "test",
  taste_persona: "Curious Newcomer",
  top_genre: null,
  critic_profile: {
    rated_titles_count: 0,
    user_average: null,
    catalog_average: null,
    divergence_delta: 0,
    critic_persona: "Unrated Explorer",
  },
  content_type_breakdown: { total_items: 0, movie: share, tv: share, preferred_type: null },
  temporal_patterns: {
    total_events: 0,
    peak_time_of_day: null,
    peak_day_of_week: null,
    time_of_day_breakdown: { morning: share },
    day_of_week_breakdown: {},
  },
  engagement_metrics: {
    discovery_ratio: null,
    watchlist_retention_rate: null,
    sentiment_approval_rate: null,
    rating_completion_rate: null,
  },
  activity_summary: {
    total_events: 0,
    unique_titles: 0,
    total_views: 0,
    total_likes: 0,
    total_dislikes: 0,
    total_ratings: 0,
    total_watchlist: 0,
    total_searches: 0,
    total_watchlist_removed: 0,
    average_rating: null,
    action_breakdown: {},
  },
  genre_affinity: [],
  rating_distribution: [],
  decade_breakdown: [],
  generated_at: "2026-10-05T15:56:18Z",
};
const populated = structuredClone(empty);
populated.activity_summary = {
  ...empty.activity_summary,
  total_events: 25,
  total_views: 12,
  unique_titles: 10,
  total_likes: 5,
  average_rating: 7.5,
  action_breakdown: { view: 12, like: 5 },
};
populated.genre_affinity = [
  { genre_id: 18, genre_name: "Drama", affinity_score: 7, share_percentage: 70 },
];
populated.rating_distribution = [{ rating_bucket: 8, count: 3, percentage: 100 }];
populated.decade_breakdown = [{ decade: "1990s", count: 4, percentage: 100 }];
populated.engagement_metrics.discovery_ratio = 2.5;
populated.temporal_patterns.total_events = 25;
populated.temporal_patterns.day_of_week_breakdown = {
  Monday: 8,
  Tuesday: 3,
  Wednesday: 4,
  Thursday: 2,
  Friday: 5,
  Saturday: 2,
  Sunday: 1,
};
populated.temporal_patterns.time_of_day_breakdown = {
  morning: { count: 8, percentage: 32 },
  afternoon: { count: 5, percentage: 20 },
  evening: { count: 10, percentage: 40 },
  night: { count: 2, percentage: 8 },
};
populated.temporal_patterns.peak_day_of_week = "Monday";
populated.temporal_patterns.peak_time_of_day = "evening";
populated.content_type_breakdown = {
  total_items: 10,
  movie: { count: 7, percentage: 70 },
  tv: { count: 3, percentage: 30 },
  preferred_type: "movie",
};
const browser = await chromium.launch();
try {
  const page = await browser.newPage();
  await page.context().addCookies([{ name: "csrftoken", value: "test", url: base }]);
  const errors = [];
  page.on("pageerror", (error) => errors.push(error.message));
  let mode = "empty";
  await page.route("**/backend/api/v1/**", (route) => {
    if (route.request().url().includes("ai/analytics/users/me/")) {
      assert.equal(route.request().method(), "GET");
      assert.equal(route.request().headers().authorization, undefined);
      if (mode === "error") return route.fulfill({ status: 503, json: {} });
      if (mode === "unauthorized") return route.fulfill({ status: 401, json: {} });
      return route.fulfill({ json: mode === "empty" ? empty : populated });
    }
    return route.fulfill({ status: 401, json: {} });
  });
  await page.goto(`${base}/profile`);
  await page.getByRole("link", { name: "Analytics", exact: true }).click();
  await page.getByText("Your cinema story starts here.").waitFor();
  await page.getByRole("heading", { name: "Curious Newcomer" }).waitFor();
  mode = "populated";
  await page.evaluate(() => window.dispatchEvent(new Event("focus")));
  await page.getByText("Drama", { exact: true }).waitFor();
  await page.getByRole("button", { name: "Likes 5", exact: true }).click();
  assert.equal(
    await page.getByRole("button", { name: "Likes 5", exact: true }).getAttribute("aria-pressed"),
    "true",
  );
  await page.getByText("2.5×", { exact: true }).waitFor();
  await page.getByRole("button", { name: "Time of day", exact: true }).click();
  assert.equal(
    await page
      .getByRole("button", { name: "Time of day", exact: true })
      .getAttribute("aria-pressed"),
    "true",
  );
  await page.getByText("View chart data", { exact: true }).first().click();
  await page.getByText("morning", { exact: true }).last().waitFor();
  await page.getByText("View chart data", { exact: true }).first().click();
  await page.getByRole("button", { name: "Weekday", exact: true }).click();
  assert.equal(await page.locator(".recharts-pie-sector").count(), 2);
  for (const width of [320, 768, 1440]) {
    await page.setViewportSize({ width, height: 1000 });
    await page.waitForTimeout(150);
    if (width === 320)
      await page.screenshot({ path: "/tmp/profile-analytics-mobile.png", fullPage: true });
    assert(
      await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth),
      `Overflow at ${width}`,
    );
  }
  await page.screenshot({ path: "/tmp/profile-analytics.png", fullPage: true });
  mode = "error";
  await page.getByRole("button", { name: "Refresh analytics" }).click();
  await page.getByRole("button", { name: "Try again" }).waitFor();
  mode = "populated";
  await page.getByRole("button", { name: "Try again" }).click();
  await page.getByText("Drama", { exact: true }).waitFor();
  mode = "unauthorized";
  await page.evaluate(() => window.dispatchEvent(new Event("auth-session-changed")));
  await page.getByRole("link", { name: "Sign in to continue" }).waitFor();
  assert.equal(await page.getByText("Drama", { exact: true }).count(), 0);
  assert.deepEqual(errors, []);
  console.log(
    "PASS: profile navigation, cookie-based GET, empty/populated states, selectable metrics, mobile widths, retry, session change and sign-in state",
  );
} finally {
  await browser.close();
}
