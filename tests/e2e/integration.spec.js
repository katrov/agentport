const { test, expect } = require("@playwright/test");

test.describe("integration", () => {
  test("unauthenticated API is protected", async ({ request }) => {
    const res = await request.get("/api/sessions", { maxRedirects: 0 });
    expect([302, 401, 403]).toContain(res.status());
  });

  test("login, API, CSRF", async ({ page }) => {
    await page.goto("/");
    console.log("E2E_DEBUG url=" + page.url());
    console.log("E2E_DEBUG content=" + (await page.content()).slice(0, 600).replace(/\s+/g, " "));
    if (page.url().includes("auth.")) {
      await page.fill("#username, input[name='username'], input[type='text'], input[type='text']", process.env.AGENTPORT_USER || "admin");
      await page.fill("#password, input[name='password'], input[type='password'], input[type='password']", process.env.AGENTPORT_PASSWORD || "");
      await page.click("#login-button, button[type='submit']");
    }
    await expect(page.locator("#ws-side, #ws-nav")).toBeVisible({ timeout: 20000 });

    const sessions = await page.request.get("/api/sessions");
    expect(sessions.status()).toBe(200);
    const data = await sessions.json();
    expect(data).toHaveProperty("sessions");
    expect(data).toHaveProperty("projects");

    const noHeader = await page.request.post("/api/sessions/start?name=shell");
    expect(noHeader.status()).toBe(403);

    const withHeader = await page.request.post("/api/sessions/start?name=shell", {
      headers: { "X-Agentport": "1" },
    });
    expect([200, 201]).toContain(withHeader.status());

    const projects = await page.request.get("/api/projects");
    expect(projects.status()).toBe(200);
  });
});
