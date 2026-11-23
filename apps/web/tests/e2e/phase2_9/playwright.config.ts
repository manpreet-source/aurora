import { defineConfig } from "@playwright/test";

/**
 * Phase 2-9 page e2e. Runs against an already-running stack (API :8000, web :3000, optional admin :3001) --
 * start it with `scripts/with_stack.sh` (see `make e2e-phase2`). Credentials come from AURORA_E2E_EMAIL/PASSWORD.
 * Uses the system Chrome (same as the a11y suite), so no browser download is needed.
 */
export default defineConfig({
  testDir: ".",
  testMatch: "*.spec.ts",
  timeout: 90_000,
  expect: { timeout: 15_000 },
  retries: 0,
  workers: 1,
  reporter: [["list"], ["json", { outputFile: "results.json" }]],
  use: {
    baseURL: process.env.AURORA_E2E_BASE_URL ?? "http://127.0.0.1:3000",
    channel: "chrome",
    viewport: { width: 1280, height: 900 },
    trace: "retain-on-failure",
    screenshot: "only-on-failure",
  },
  projects: [{ name: "chrome" }],
});
