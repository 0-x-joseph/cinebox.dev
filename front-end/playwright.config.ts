import { existsSync } from "node:fs";
import { loadEnvFile } from "node:process";
import { defineConfig, devices } from "@playwright/test";

if (existsSync(".env.e2e.local")) loadEnvFile(".env.e2e.local");
const baseURL = process.env.TEST_BASE_URL || "http://localhost:3000";
const url = new URL(baseURL);
const external = process.env.E2E_EXTERNAL_SERVER === "1";
if (!external && !["localhost", "127.0.0.1"].includes(url.hostname)) {
  throw new Error("Set E2E_EXTERNAL_SERVER=1 when testing a remote frontend.");
}

export default defineConfig({
  testDir: "./tests/e2e",
  fullyParallel: false,
  workers: 1,
  forbidOnly: !!process.env.CI,
  retries: process.env.CI ? 2 : 0,
  timeout: 60_000,
  expect: { timeout: 15_000 },
  reporter: [["list"], ["html", { open: "never" }]],
  use: {
    baseURL,
    screenshot: "only-on-failure",
    trace: "on-first-retry",
    reducedMotion: "reduce",
    serviceWorkers: "block",
    launchOptions: process.env.BROWSER_PATH ? { executablePath: process.env.BROWSER_PATH } : {},
  },
  projects: [
    {
      name: "mocked-chromium",
      testMatch: "**/mocked/*.spec.ts",
      use: { ...devices["Desktop Chrome"] },
    },
    { name: "mocked-mobile", testMatch: "**/mocked/*.spec.ts", use: { ...devices["Pixel 7"] } },
    {
      name: "live-chromium",
      testMatch: "**/live/*.spec.ts",
      use: { ...devices["Desktop Chrome"] },
    },
    { name: "live-mobile", testMatch: "**/live/*.spec.ts", use: { ...devices["Pixel 7"] } },
  ],
  webServer: external
    ? undefined
    : {
        command: `npm run dev -- --hostname ${url.hostname} --port ${url.port || "3000"}`,
        url: baseURL,
        reuseExistingServer: !process.env.CI,
        timeout: 120_000,
      },
});
