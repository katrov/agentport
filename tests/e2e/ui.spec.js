const { test, expect } = require("@playwright/test");

async function login(page) {
  const res = await page.request.post("https://auth.agentport.localhost/api/firstfactor", {
    data: {
      username: process.env.AGENTPORT_USER || "admin",
      password: process.env.AGENTPORT_PASSWORD || "",
    },
  });
  expect(res.ok(), "Authelia login").toBeTruthy();
}

test.describe("UI smoke", () => {
  test("light theme, English UI and custom select", async ({ page }, testInfo) => {
    await login(page);
    await page.goto("/interface.html");
    await page.evaluate(() => {
      localStorage.setItem("agentport:theme", "light");
      localStorage.setItem("agentport:lang", "en");
    });
    await page.reload();
    await expect(page.locator("html")).toHaveAttribute("lang", "en");
    await expect(page.locator("html")).toHaveAttribute("data-theme", "light");
    const background = await page.evaluate(() => getComputedStyle(document.body).backgroundColor);
    expect(background).not.toBe("rgb(38, 38, 43)");
    await page.locator(".agentport-select__button").first().click();
    await expect(page.locator(".agentport-select__menu:not([hidden])")).toBeVisible();
    await testInfo.attach("interface-light-en", {
      body: await page.screenshot({ fullPage: true }),
      contentType: "image/png",
    });
  });

  test.describe("mobile", () => {
    test.use({ viewport: { width: 390, height: 844 } });

    test("workspace fits the viewport", async ({ page }, testInfo) => {
      await login(page);
      await page.goto("/");
      await expect(page.locator("#ws-side")).toBeVisible({ timeout: 20000 });
      const overflow = await page.evaluate(() =>
        Math.max(document.documentElement.scrollWidth, document.body.scrollWidth) - window.innerWidth,
      );
      expect(overflow).toBeLessThanOrEqual(2);
      await testInfo.attach("workspace-mobile", {
        body: await page.screenshot({ fullPage: true }),
        contentType: "image/png",
      });
    });
  });
});
