import { expect, test } from "@playwright/test";

// Integration smoke test: needs the local Compose stack (README "Getting started") and goes through the
// Vite proxy to the real backend /readyz. No mocks.
test("the health page shows live readiness from the real backend", async ({ page }) => {
  const readyz = page.waitForResponse((r) => r.url().endsWith("/readyz"));
  // Since Phase 2, "/" leads to sign-in or the user's org; the health page stays public at /health.
  await page.goto("/health");
  const response = await readyz;
  expect(response.status()).toBe(200);
  expect(await response.json()).toMatchObject({ status: "ready", role: "api" });

  await expect(page.getByRole("heading", { level: 1, name: "System health" })).toBeVisible();
  // The badge pairs an icon with text (status is never shown by colour alone): "✓ Ready".
  const api = page.getByRole("region", { name: "API" });
  await expect(api.getByText(/^✓ Ready$/)).toBeVisible();
  const checks = page.getByRole("table", { name: "Dependency checks reported by the API" });
  await expect(checks.getByRole("rowheader", { name: "Database" })).toBeVisible();
  await expect(checks.getByText("Up to date")).toBeVisible();
});
