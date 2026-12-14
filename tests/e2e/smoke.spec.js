const { test, expect } = require("@playwright/test");

test("portal responds", async ({ page }) => {
  const res = await page.goto("/");
  expect(res, "response").toBeTruthy();
  expect(res.status()).toBeLessThan(500);
});

test("login -> workspace", async ({ page }) => {
  const login = await page.request.post("https://auth.agentport.localhost/api/firstfactor", {
    data: {
      username: process.env.AGENTPORT_USER || "admin",
      password: process.env.AGENTPORT_PASSWORD || "",
    },
  });
  expect(login.ok(), "Authelia login").toBeTruthy();
  await page.goto("/");
  await expect(page.locator("#ws-side, #ws-nav, #grid-view").first()).toBeVisible({ timeout: 20000 });
});
