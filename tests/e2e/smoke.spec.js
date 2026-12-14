const { test, expect } = require("@playwright/test");

test("portal responds", async ({ page }) => {
  const res = await page.goto("/");
  expect(res, "response").toBeTruthy();
  expect(res.status()).toBeLessThan(500);
});

test("login -> workspace", async ({ page }) => {
  await page.goto("/");
  console.log("E2E_DEBUG smoke url=" + page.url());
  console.log("E2E_DEBUG smoke content=" + (await page.content()).slice(0, 600).replace(/\s+/g, " "));
  const user = page.locator("#username, input[name='username'], input[type='text'], input[type='text']");
  if (await user.count()) {
    await user.first().fill(process.env.AGENTPORT_USER || "admin");
    await page.locator("#password, input[name='password'], input[type='password'], input[type='password']").first().fill(process.env.AGENTPORT_PASSWORD || "");
    await page.locator("#login-button, button[type='submit']").first().click();
  }
  await expect(page.locator("#ws-side, #ws-nav, #grid-view")).toBeVisible({ timeout: 20000 });
});
