import { test, expect } from "@playwright/test";

test("renders StemForge upload studio", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByRole("heading", { name: "StemForge" })).toBeVisible();
  await expect(page.getByText(/Drop your track to forge 6 stems/i)).toBeVisible();
  await expect(page.getByText(/best-effort/i)).toBeVisible();
});
