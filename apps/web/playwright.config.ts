import path from "node:path";
import { defineConfig, devices } from "@playwright/test";

const projectRoot = path.resolve(import.meta.dirname, "../..");

export default defineConfig({
  testDir: "./e2e",
  globalSetup: "./e2e/global-setup.ts",
  timeout: 60_000,
  fullyParallel: false,
  workers: 1,
  reporter: "list",
  use: {
    baseURL: "http://127.0.0.1:5173",
    trace: "retain-on-failure",
    screenshot: "only-on-failure",
  },
  webServer: [
    {
      command: `${path.join(projectRoot, ".venv", "Scripts", "traffic-junction.exe")} api --host 127.0.0.1 --port 8000`,
      cwd: projectRoot,
      url: "http://127.0.0.1:8000/api/v1/health",
      reuseExistingServer: false,
      timeout: 60_000,
      env: {
        TRAFFIC_JUNCTION_PROJECTS_ROOT: path.join(import.meta.dirname, "test-results", "projects"),
      },
    },
    {
      command: "npm run dev -- --host 127.0.0.1 --port 5173",
      cwd: import.meta.dirname,
      url: "http://127.0.0.1:5173",
      reuseExistingServer: false,
      timeout: 60_000,
    },
  ],
  projects: [{ name: "chromium", use: { ...devices["Desktop Chrome"] } }],
});
