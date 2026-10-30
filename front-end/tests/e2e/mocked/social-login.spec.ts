import { test, expect } from "../support/mock-api";

for (const provider of ["Google", "42"]) {
  test(`returning from unfinished ${provider} sign-in unlocks the restored form`, async ({
    page,
  }) => {
    // Keep the document alive to exercise the state restored by Back/Forward cache.
    await page.route("**/auth/social/*/login/", (route) => route.fulfill({ status: 204 }));
    await page.goto("/login?next=%2Fusers%2Fe2e-public");
    await page.getByRole("button", { name: `Continue with ${provider}`, exact: true }).click();
    await expect(page.getByRole("button", { name: "Signing in…", exact: true })).toBeDisabled();
    await page.evaluate(() =>
      window.dispatchEvent(new PageTransitionEvent("pageshow", { persisted: true })),
    );
    await expect(page.getByRole("button", { name: "Sign in", exact: true })).toBeEnabled();
    await expect(page.getByLabel("Username", { exact: true })).toBeEnabled();
    await expect(
      page.getByRole("button", { name: `Continue with ${provider}`, exact: true }),
    ).toBeEnabled();
    expect(await page.evaluate(() => sessionStorage.getItem("social_return_path"))).toBe(
      "/users/e2e-public",
    );
    // A second attempt also proves that the submission ref was unlocked.
    await page.getByRole("button", { name: `Continue with ${provider}`, exact: true }).click();
    await expect(
      page.getByRole("button", { name: `Connecting to ${provider}…`, exact: true }),
    ).toBeVisible();
  });
}
