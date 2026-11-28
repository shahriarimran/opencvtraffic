import { expect, test } from "@playwright/test";
import path from "node:path";

test("manual four-leg project runs Stage 7 and exports a report", async ({ page }) => {
  const screenshots = path.resolve(import.meta.dirname, "../../../artifacts/gui-v1.1");
  await page.goto("/");
  await page.getByRole("button", { name: /New Manual Junction/ }).click();
  await page.getByLabel("Project name").fill("Playwright four leg");
  await page.getByLabel("Junction name").fill("E2E Junction");
  await page.getByRole("button", { name: "Continue" }).click();
  await page.getByRole("button", { name: "Continue" }).click();
  await page.getByRole("button", { name: "Continue" }).click();
  await page.getByRole("button", { name: "Continue" }).click();
  await page.getByRole("button", { name: "Continue" }).click();
  await page.getByRole("button", { name: "Continue" }).click();
  await page.getByRole("button", { name: "Create project" }).click();
  await expect(page.getByRole("heading", { name: "Geometry editor" })).toBeVisible();
  await page.screenshot({
    path: path.join(screenshots, "main-workbench.png"),
    fullPage: true,
  });
  await page.screenshot({
    path: path.join(screenshots, "geometry-view.png"),
    fullPage: true,
  });
  await page.getByRole("link", { name: "Demand" }).click();
  for (let index = 0; index < 4; index += 1) {
    await page.getByRole("button", { name: "Add row" }).click();
  }
  const approaches = ["north_approach", "south_approach", "east_approach", "west_approach"];
  const movements = ["north_to_south", "south_to_north", "east_to_west", "west_to_east"];
  const rows = page.locator("tbody tr");
  for (let index = 0; index < 4; index += 1) {
    await rows.nth(index).locator("input").nth(0).fill(approaches[index]!);
    await rows.nth(index).locator("input").nth(2).fill(movements[index]!);
    await rows
      .nth(index)
      .getByLabel(/Vehicle count/)
      .fill(String(100 - index * 10));
  }
  await page.getByRole("button", { name: "Save demand" }).click();
  await page.getByRole("link", { name: "Lane Groups" }).click();
  await page.getByRole("button", { name: "Create explicit two-phase draft" }).click();
  const engineeringSaved = page.waitForResponse(
    (response) => response.url().includes("/engineering") && response.request().method() === "PUT",
  );
  await page.getByRole("button", { name: "Save engineering configuration" }).click();
  expect((await engineeringSaved).status()).toBe(200);
  await page.getByRole("link", { name: "Phases" }).click();
  await expect(page.getByRole("heading", { name: "Phase designer" })).toBeVisible();
  await page.getByRole("button", { name: "Add phase" }).click();
  await page.locator(".movement-grid button").first().click();
  await page.screenshot({
    path: path.join(screenshots, "phase-design.png"),
    fullPage: true,
  });
  await page.getByRole("button", { name: "Save phase plan" }).click();
  await page.getByRole("link", { name: "Analysis" }).click();
  await page.getByRole("button", { name: "Run Stage 7" }).click();
  await expect(page.getByRole("heading", { name: "Engineering results" })).toBeVisible();
  await expect(page.getByText("GN actual allocation (s)")).toBeVisible();
  await expect(page.locator("strong").filter({ hasText: "Σ(KN + aN + RN)" })).toBeVisible();
  await page.screenshot({
    path: path.join(screenshots, "results-view.png"),
    fullPage: true,
  });
  await page.getByRole("link", { name: "Signal Timing" }).click();
  await expect(page.getByRole("heading", { name: /Signal timing diagram/ })).toBeVisible();
  await page.screenshot({
    path: path.join(screenshots, "timing-diagram.png"),
    fullPage: true,
  });
  await page.getByRole("link", { name: "Tables" }).click();
  await expect(page.getByRole("heading", { name: "Table Viewer" })).toBeVisible();
  await page.screenshot({
    path: path.join(screenshots, "table-viewer.png"),
    fullPage: true,
  });
  await page.getByRole("link", { name: "Scenarios" }).click();
  await page.getByRole("button", { name: "Duplicate scenario" }).click();
  await expect(
    page.locator("#main-content strong").filter({ hasText: "alternative" }),
  ).toBeVisible();
  await page.getByLabel("Active scenario").selectOption({ label: "alternative" });
  await page.getByRole("link", { name: "Analysis" }).click();
  await page.getByRole("button", { name: "Run Stage 7" }).click();
  await expect(page.getByRole("heading", { name: "Engineering results" })).toBeVisible();
  await page.getByRole("link", { name: "Scenarios" }).click();
  await page.getByRole("button", { name: "Compare selected" }).click();
  await expect(page.getByRole("columnheader", { name: "PCU demand" })).toBeVisible();
  await page.screenshot({
    path: path.join(screenshots, "scenario-comparison.png"),
    fullPage: true,
  });
  await page.getByRole("link", { name: "Reports" }).click();
  await page.getByRole("button", { name: "Generate report" }).click();
  await expect(page.getByRole("link", { name: "engineering_report.html" })).toBeVisible();
});
