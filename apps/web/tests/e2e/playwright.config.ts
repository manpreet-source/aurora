import { defineConfig } from "@playwright/test";

/**
 * Runs against an already-running stack (API :8000, web :3000) -- it does not start servers.
 * Env: AURORA_E2E_BASE_URL, AURORA_E2E_EMAIL, AURORA_E2E_PASSWORD (no credentials are committed).
 */
export default defineConfig({
  testDir: ".",
  testMatch: "*.spec.ts",
  timeout: 60_000,
  expect: { timeout: 10_000 },
  retries: 0,
  workers: 1,
  reporter: [["list"], ["json", { outputFile: "results.json" }]],
  use: {
    baseURL: process.env.AURORA_E2E_BASE_URL ?? "http://127.0.0.1:3000",
    trace: "retain-on-failure",
    screenshot: "only-on-failure",
  },
  projects: [{ name: "chromium", use: { browserName: "chromium" } }],
});
