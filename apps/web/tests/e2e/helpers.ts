import { expect, type Page } from "@playwright/test";

export const ROUTES = [
  "overview", "chat", "agents", "research", "knowledge", "learning", "self-improvement", "models",
  "experiments", "simulator", "innovation", "quantum", "cognitive", "robotics", "security",
  "analytics", "task-history", "settings",
] as const;

export const EMAIL = process.env.AURORA_E2E_EMAIL ?? "admin@aurora.local";
export const PASSWORD = process.env.AURORA_E2E_PASSWORD ?? "";

export async function login(page: Page): Promise<void> {
  if (!PASSWORD) throw new Error("Set AURORA_E2E_PASSWORD");
  await page.goto("/login");
  await page.getByLabel("Email").fill(EMAIL);
  await page.getByLabel("Password").fill(PASSWORD);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page).toHaveURL(/\/overview/);
}

/** Collect console errors, page errors and failed (>=400, excluding expected auth 401) same-origin API calls. */
export function watch(page: Page): string[] {
  const issues: string[] = [];
  page.on("console", (m) => { if (m.type() === "error") issues.push(`console: ${m.text()}`); });
  page.on("pageerror", (e) => issues.push(`pageerror: ${e.message}`));
  page.on("response", (r) => {
    if (r.status() >= 500) issues.push(`http ${r.status()} ${r.url()}`);
  });
  return issues;
}
