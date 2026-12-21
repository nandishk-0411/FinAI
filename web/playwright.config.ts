import { defineConfig } from "@playwright/test";

// Run the built portal against a clean local server. PW_CHANNEL=msedge uses an installed browser
// (no download); CI installs Chromium with `npx playwright install --with-deps chromium`.
export default defineConfig({
  testDir: "./e2e",
  timeout: 120_000,
  workers: 1,
  fullyParallel: false,
  reporter: [["list"]],
  use: { baseURL: "http://127.0.0.1:8765", channel: process.env.PW_CHANNEL || undefined, trace: "retain-on-failure" },
  webServer: {
    command: `${process.env.E2E_PYTHON || "python"} e2e/server.py`,
    url: "http://127.0.0.1:8765/api/health",
    reuseExistingServer: false,
    timeout: 90_000,
  },
});
