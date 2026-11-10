import { test, expect, member } from "../support/mock-api";

test("profile validates only edits and sends normalized PATCH values", async ({ page, api }) => {
  api.signedIn = true;
  let profile = { ...member, email: "alice@example.com", language: "", bio: "", is_private: false };
  const patches: string[] = [];
  await page.route(/\/backend\/api\/v1\/users\/me\/?$/, async (route) => {
    if (route.request().method() === "PATCH") {
      const body = route.request().postData() || "";
      patches.push(body);
      profile = { ...profile, display_name: "Alice" };
    }
    await route.fulfill({ json: { success: true, data: profile } });
  });
  await page.goto("/profile");
  await expect(page.getByLabel("Email address", { exact: true })).toHaveAttribute("readonly", "");
  await page.getByLabel("Username", { exact: true }).fill("invalid name!");
  await page.getByRole("button", { name: "Save changes", exact: true }).click();
  await expect(page.getByText("Use letters, numbers, or @ . + - _ only.")).toBeVisible();
  expect(patches).toHaveLength(0);
  await page.getByRole("button", { name: "Discard changes" }).click();
  await page.getByLabel("Display name", { exact: true }).fill(" Alice ");
  await page.getByRole("button", { name: "Save changes", exact: true }).click();
  await expect(page.getByText("Your changes are saved.", { exact: true })).toBeVisible();
  expect(patches).toHaveLength(1);
  expect(patches[0]).toContain('name="display_name"\r\n\r\nAlice\r\n');
  for (const field of ["email", "language", "bio"])
    expect(patches[0]).not.toContain(`name="${field}"`);
});

test("login sends parsed credentials without an unsupported password cap", async ({ page }) => {
  const credentials: unknown[] = [];
  await page.route(/\/backend\/api\/v1\/auth\/token\/?$/, async (route) => {
    credentials.push(route.request().postDataJSON());
    await route.fulfill({ status: 401, json: { detail: "Invalid credentials." } });
  });
  await page.goto("/login");
  await page.getByLabel("Username", { exact: true }).fill(" alice ");
  const password = "x".repeat(129);
  await page.getByLabel("Password", { exact: true }).fill(` ${password} `);
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  await expect.poll(() => credentials.length).toBe(1);
  expect(credentials[0]).toEqual({ username: "alice", password });
  await expect(
    page.getByText("That username or password is not correct. Check your details and try again."),
  ).toBeVisible();
});
