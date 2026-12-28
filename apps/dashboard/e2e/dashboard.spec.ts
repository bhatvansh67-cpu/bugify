import { test, expect } from "@playwright/test";

test("dashboard happy-path navigation across all screens", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByRole("navigation", { name: "Primary navigation" })).toBeVisible();

  await page.getByRole("link", { name: "Commits" }).click();
  await expect(page).toHaveURL(/\/commits/);
  await expect(page.getByRole("heading", { name: "Commits" })).toBeVisible();

  await page.getByRole("link", { name: "Findings" }).click();
  await expect(page).toHaveURL(/\/findings/);
  await expect(page.getByRole("heading", { name: "Findings" })).toBeVisible();

  await page.getByRole("link", { name: "Regressions" }).click();
  await expect(page).toHaveURL(/\/regressions/);
  await expect(page.getByRole("heading", { name: "Regressions & Origins" })).toBeVisible();

  await page.getByRole("link", { name: "Compare any two commits" }).click();
  await expect(page).toHaveURL(/\/compare/);
  await expect(page.getByRole("heading", { name: /Compare Commits/i })).toBeVisible();

  await page.getByRole("link", { name: "Reports" }).click();
  await expect(page).toHaveURL(/\/reports/);
  await expect(page.getByRole("heading", { name: "Reports" })).toBeVisible();

  await page.getByRole("link", { name: "Settings" }).click();
  await expect(page).toHaveURL(/\/settings/);
  await expect(page.getByRole("heading", { name: "Local AI runtime" })).toBeVisible();
});
