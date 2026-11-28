import { expect, test } from "@playwright/test";

test("workbench selection, inspector editing, and session persistence", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("button", { name: /New Manual Junction/ }).click();
  await page.getByLabel("Project name").fill("Workbench interaction");
  await page.getByLabel("Junction name").fill("Selection Junction");
  for (let step = 0; step < 6; step += 1) {
    await page.getByRole("button", { name: "Continue" }).click();
  }
  const creation = page.waitForResponse(
    (response) =>
      response.url().endsWith("/api/v1/projects") && response.request().method() === "POST",
  );
  await page.getByRole("button", { name: "Create project" }).click();
  expect((await creation).status()).toBe(201);
  await expect(page.getByRole("heading", { name: "Geometry editor" })).toBeVisible();
  await page.getByRole("button", { name: "Lane", exact: true }).click();
  await page.getByRole("button", { name: "Add selected shape" }).click();
  await page.getByRole("button", { name: "Save geometry" }).click();
  await expect(page.getByRole("link", { name: "lane polygon 1" })).toBeVisible();
  await page.getByRole("link", { name: "lane polygon 1" }).click();
  const inspectorLabel = page.locator(".inspector-panel").getByLabel("Label");
  await expect(inspectorLabel).toHaveValue("lane polygon 1");
  await inspectorLabel.fill("North inbound lane");
  await page.getByRole("button", { name: "Apply properties" }).click();
  await page.getByRole("button", { name: "Save geometry" }).click();
  await page.getByRole("tab", { name: "Warnings" }).last().click();
  await expect(page.getByRole("tablist", { name: "Output" })).toBeVisible();

  const separator = page.getByRole("separator", { name: "Resize Model Explorer" });
  await separator.focus();
  await page.keyboard.press("ArrowRight");
  await expect(separator).toHaveAttribute("aria-valuenow", "250");
  await page.getByLabel("Collapse Output").click();
  await page.getByRole("link", { name: "Demand" }).click();
  await page.reload();
  await expect(page.getByLabel("Expand Output")).toBeVisible();
  await expect(page.getByRole("tab", { name: "Demand" })).toHaveAttribute("aria-selected", "true");
  await expect(page.getByRole("separator", { name: "Resize Model Explorer" })).toHaveAttribute(
    "aria-valuenow",
    "250",
  );
});
