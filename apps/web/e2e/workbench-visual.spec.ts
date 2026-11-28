import { expect, test } from "@playwright/test";

const masks = (page: import("@playwright/test").Page) => [
  page.locator(".workbench-statusbar"),
  page.locator(".output-body"),
  page.locator(".model-tree"),
  page.locator(".analysis-run"),
];

test("stable workbench states match visual baselines", async ({ page }) => {
  await page.setViewportSize({ width: 1920, height: 1080 });
  await page.goto("/");
  await expect(page).toHaveScreenshot("empty-workbench-1920.png", {
    animations: "disabled",
    maxDiffPixelRatio: 0.02,
    mask: masks(page),
  });

  await page.getByRole("link", { name: "Playwright four leg" }).click();
  await expect(page.getByRole("heading", { name: "Geometry editor" })).toBeVisible();
  await expect(page).toHaveScreenshot("geometry-workbench-1920.png", {
    animations: "disabled",
    maxDiffPixelRatio: 0.02,
    mask: masks(page),
  });

  await page.setViewportSize({ width: 1366, height: 768 });
  await page.getByRole("link", { name: "Analysis" }).click();
  await expect(page.getByRole("heading", { name: "Engineering results" })).toBeVisible();
  await expect(page).toHaveScreenshot("results-workbench-1366.png", {
    animations: "disabled",
    maxDiffPixelRatio: 0.02,
    mask: masks(page),
  });
  await page.getByRole("link", { name: "Signal Timing" }).click();
  await expect(page.getByRole("heading", { name: /Signal timing diagram/ })).toBeVisible();
  await expect(page).toHaveScreenshot("timing-workbench-1366.png", {
    animations: "disabled",
    maxDiffPixelRatio: 0.02,
    mask: masks(page),
  });
});
