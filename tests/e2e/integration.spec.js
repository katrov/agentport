const { test, expect } = require("@playwright/test");

test.describe("integration", () => {
  test("unauthenticated API is protected", async ({ request }) => {
    const res = await request.get("/api/sessions", { maxRedirects: 0 });
    expect([302, 401, 403]).toContain(res.status());
  });

  test("login, API, CSRF", async ({ page }) => {
    const authUrl = process.env.AGENTPORT_AUTH_URL || "https://auth.agentport.localhost";
    const login = await page.request.post(`${authUrl}/api/firstfactor`, {
    data: {
      username: process.env.AGENTPORT_USER || "admin",
      password: process.env.AGENTPORT_PASSWORD || "",
    },
  });
  expect(login.ok(), "Authelia login").toBeTruthy();

    await page.goto("/");
    await expect(page.locator("#ws-side, #ws-nav").first()).toBeVisible({ timeout: 20000 });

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

    const sys = await page.request.get("/api/sys");
    expect(sys.status()).toBe(200);
    expect(await sys.json()).toHaveProperty("sys");

    const clipboard = await page.request.get("/api/clipboard");
    expect(clipboard.status()).toBe(200);
  });
});
