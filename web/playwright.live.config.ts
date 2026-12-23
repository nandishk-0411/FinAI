import { defineConfig } from "@playwright/test";

// A journey against an already running local stack with a real model. Never part of the normal run.
export default defineConfig({
  testDir: "./e2e-live", workers: 1, timeout: 900_000, reporter: [["list"]],
  use: { baseURL: process.env.LIVE_URL || "http://127.0.0.1:8795", viewport: { width: 1440, height: 900 }, actionTimeout: 60_000 },
});
