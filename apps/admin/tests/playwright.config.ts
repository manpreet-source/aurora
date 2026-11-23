import { defineConfig } from "@playwright/test";

/**
 * Admin console tests. Run against a running stack (API :8000, admin :3001):
 *   scripts/with_stack.sh bash -c 'cd apps/admin/tests && npx playwright test'
 * Env (exported by scripts/with_stack.sh): ADMIN_URL, AURORA_E2E_EMAIL, AURORA_E2E_PASSWORD.
 * Uses the system Chrome (no browser download).
 */
export default defineConfig({
  testDir: ".",
  testMatch: "*.spec.ts",
  timeout: 90_000,
  expect: { timeout: 15_000 },
  workers: 1,
  retries: 0,
  reporter: [["list"], ["json", { outputFile: "results.json" }]],
  use: {
    baseURL: process.env.ADMIN_URL ?? "http://127.0.0.1:3001",
    channel: "chrome",
    viewport: { width: 1280, height: 900 },
    trace: "retain-on-failure",
    screenshot: "only-on-failure",
  },
});
