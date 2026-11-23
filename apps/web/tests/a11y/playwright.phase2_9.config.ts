import { defineConfig } from "@playwright/test";

// Same setup as playwright.config.ts (system Chrome, needs the running stack) but for the Phase 2-9 interactive-state audit.
export default defineConfig({
  testDir: ".",
  testMatch: "axe-phase2_9.spec.ts",
  timeout: 90_000,
  workers: 1,
  reporter: [["list"]],
  use: { baseURL: process.env.A11Y_BASE_URL ?? "http://127.0.0.1:3000", channel: "chrome", viewport: { width: 1280, height: 800 } },
});
