const { test, expect } = require("@playwright/test");

test("portal responds", async ({ page }) => {
  const res = await page.goto("/");
  expect(res, "response").toBeTruthy();
  expect(res.status()).toBeLessThan(500);
});

test("login screen or workspace", async ({ page }) => {
  await page.goto("/");
  const auth = page.locator("#username, input[name='username'], #login-button");
  const workspace = page.locator("#ws-side, #ws-nav, #grid-view");
  await expect(auth.first().or(workspace.first())).toBeVisible({ timeout: 15000 });
});
