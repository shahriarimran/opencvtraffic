import { expect, test } from "@playwright/test";
import path from "node:path";

test("MP4 upload and reference-frame extraction do not run inference", async ({ page }) => {
  const screenshots = path.resolve(import.meta.dirname, "../../../artifacts/gui-v1.1");
  await page.goto("/");
  await page.getByRole("button", { name: /Analyze MP4/ }).click();
  await page.getByLabel("Project name").fill("Video E2E");
  await page.getByLabel("Junction name").fill("Camera Junction");
  await page.getByRole("button", { name: "Continue" }).click();
  await page.getByLabel("Video-assisted MP4").check();
  for (let step = 0; step < 5; step += 1) {
    await page.getByRole("button", { name: "Continue" }).click();
  }
  await page.getByRole("button", { name: "Create project" }).click();
  await page
    .getByLabel("MP4 source")
    .setInputFiles(path.join(import.meta.dirname, "fixtures", "tiny.mp4"));
  await expect(page.getByText(/stored with checksum/)).toBeVisible();
  await page.getByRole("button", { name: "Extract reference frame" }).click();
  await expect(page.getByText(/Reference frame ready/)).toBeVisible();
  await expect(page.getByText(/No YOLO or ByteTrack/)).toBeVisible();
  await page.screenshot({ path: path.join(screenshots, "video-view.png"), fullPage: true });
});
