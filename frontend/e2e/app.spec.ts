import { expect, test } from "@playwright/test";
import { installApiMocks, MOCK_META } from "./mocks";

test.describe("Multi-Agent Assistant End-to-End Flow (Mocked Backend)", () => {
  test("landing -> guest demo -> streamed chat -> pending approval -> telemetry/logs -> sign out", async ({
    page,
  }) => {
    const pageErrors: string[] = [];
    page.on("pageerror", (err) => pageErrors.push(err.message));

    await installApiMocks(page);

    // 1. Landing page renders /meta and launches guest demo
    await page.goto("/");
    await expect(page.getByRole("heading", { name: "Specialized AI Agents With Safe Approvals" })).toBeVisible();
    await expect(page.getByText("4 Active Agents")).toBeVisible();

    await page.getByRole("button", { name: "Try Interactive Demo" }).click();
    await page.waitForURL("**/app");

    // 2. Workspace loads and streams mocked chat + pending action card
    const composer = page.getByPlaceholder("Ask Research, Email, Calendar, or Travel agents...");
    await expect(composer).toBeVisible();
    await composer.fill("Email team@example.com about tomorrow's sync");
    await page.getByRole("button", { name: "Send" }).click();

    await expect(page.getByText("I drafted the email to team@example.com for your review.")).toBeVisible();
    await expect(page.getByText("Send email to team@example.com — Subject: Tomorrow Sync").first()).toBeVisible();
    await expect(page.getByText("SIMULATED [DEMO]").first()).toBeVisible();

    // 3. Approve pending action and confirm status transitions to executed
    await page.getByRole("button", { name: "Approve" }).first().click();
    await expect(page.getByText("[DEMO] Simulated email queued for team@example.com.").first()).toBeVisible();
    await expect(page.getByText("executed").first()).toBeVisible();

    // 4. Open Operations Console (closed by default) and inspect telemetry quotas & action logs
    await expect(page.getByText("Operations Console")).toBeHidden();
    await page.getByRole("button", { name: /Console/i }).click();
    await expect(page.getByText("Operations Console")).toBeVisible();

    await page.getByRole("button", { name: "Quotas" }).click();
    await expect(page.getByText("Daily Spending Quotas")).toBeVisible();
    await expect(page.getByText("llm_calls")).toBeVisible();

    await page.getByRole("button", { name: "Logs" }).click();
    await expect(page.getByText("propose_send_email")).toBeVisible();

    // 5. Sign out clears session and returns to /login
    await page.getByRole("button", { name: "Sign Out" }).click();
    await page.waitForURL("**/login");
    await expect(page.getByRole("heading", { name: /Sign in to Multi-Agent Assistant/i })).toBeVisible();

    expect(pageErrors).toEqual([]);
  });

  test("login tabs and compliance routes render cleanly without runtime errors", async ({ page }) => {
    const pageErrors: string[] = [];
    page.on("pageerror", (err) => pageErrors.push(err.message));

    await installApiMocks(page);

    await page.goto("/login");
    await expect(page.getByRole("button", { name: "Launch Instant Guest Demo" })).toBeVisible();

    await page.getByRole("button", { name: "Sign Up" }).click();
    await page.getByRole("button", { name: "Reset" }).click();
    await page.getByRole("button", { name: "Sign In", exact: true }).click();

    await page.goto("/privacy");
    await expect(page.getByRole("heading").first()).toBeVisible();

    await page.goto("/terms");
    await expect(page.getByRole("heading").first()).toBeVisible();

    expect(pageErrors).toEqual([]);
  });

  test("degraded or cold-starting /meta shows retry banner and recovers cleanly", async ({ page }) => {
    const pageErrors: string[] = [];
    page.on("pageerror", (err) => pageErrors.push(err.message));

    await installApiMocks(page);
    let failMeta = true;
    await page.route("**/meta", async (route) => {
      if (failMeta) {
        await route.fulfill({
          status: 503,
          contentType: "application/json",
          body: JSON.stringify({ detail: "Service waking up" }),
        });
        return;
      }
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(MOCK_META),
      });
    });

    await page.goto("/");
    await expect(page.getByText("Backend metadata unavailable")).toBeVisible();
    await expect(page.getByText(/wake from idle sleep/i)).toBeVisible();

    failMeta = false;
    await page.getByRole("button", { name: "Retry Connection" }).click();
    await expect(page.getByText("4 Active Agents")).toBeVisible();
    await expect(page.getByText("Backend metadata unavailable")).toBeHidden();

    expect(pageErrors).toEqual([]);
  });
});
