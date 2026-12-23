import { defineConfig } from "@playwright/test";

// Run the built portal against a clean local server. PW_CHANNEL=msedge uses an installed browser
// (no download); CI installs Chromium with `npx playwright install --with-deps chromium`.
const PORT = process.env.E2E_PORT || "8765"; // one port per Claude session so parallel runs never collide

export default defineConfig({
  testDir: "./e2e",
  timeout: 120_000,
  workers: 1,
  fullyParallel: false,
  reporter: [["list"]],
  use: { baseURL: `http://127.0.0.1:${PORT}`, channel: process.env.PW_CHANNEL || undefined, trace: "retain-on-failure" },
  webServer: {
    command: `${process.env.E2E_PYTHON || "python"} e2e/server.py`,
    url: `http://127.0.0.1:${PORT}/api/health`,
    reuseExistingServer: false,
    stdout: process.env.E2E_PARSER === "docling" ? "pipe" : "ignore", // what the reader did with each file
    timeout: 90_000,
  },
});
