import { defineConfig } from "@playwright/test";

// Uses the system Chrome (no browser download). Requires a running web app (default :3000);
// authenticated routes additionally need the API and A11Y_EMAIL / A11Y_PASSWORD.
export default defineConfig({
  testDir: ".",
  testMatch: "axe.spec.ts",
  timeout: 60_000,
  workers: 1,
  reporter: [["list"]],
  use: { baseURL: process.env.A11Y_BASE_URL ?? "http://127.0.0.1:3000", channel: "chrome", viewport: { width: 1280, height: 800 } },
});
