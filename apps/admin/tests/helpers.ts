import { expect, type Page } from "@playwright/test";

export const OWNER_EMAIL = process.env.AURORA_E2E_EMAIL ?? "";
export const OWNER_PASSWORD = process.env.AURORA_E2E_PASSWORD ?? "";
export const uid = (): string => Math.random().toString(36).slice(2, 8);

export const SECTIONS = [
  { path: "/users", heading: "Users" },
  { path: "/roles", heading: "Roles and permissions" },
  { path: "/tenant", heading: "Tenant" },
  { path: "/audit", heading: "Audit log" },
  { path: "/settings", heading: "System settings" },
  { path: "/backups", heading: "Backups" },
] as const;

export async function signIn(page: Page, email: string, password: string): Promise<void> {
  if (!password) throw new Error("Set AURORA_E2E_PASSWORD (scripts/with_stack.sh exports it)");
  await page.goto("/login");
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password").fill(password);
  await page.getByRole("button", { name: "Sign in" }).click();
  await page.waitForURL((u) => !u.pathname.startsWith("/login"));
}

export const signInOwner = (page: Page): Promise<void> => signIn(page, OWNER_EMAIL, OWNER_PASSWORD);

/** Console errors, page errors and 5xx responses. */
export function watch(page: Page): string[] {
  const issues: string[] = [];
  page.on("console", (m) => { if (m.type() === "error") issues.push(`console: ${m.text()}`); });
  page.on("pageerror", (e) => issues.push(`pageerror: ${e.message}`));
  page.on("response", (r) => { if (r.status() >= 500) issues.push(`http ${r.status()} ${r.url()}`); });
  return issues;
}

/** Authenticated API call with the browser session (cookie + CSRF double-submit); set-up and assertions only. */
export async function apiCall<T = unknown>(page: Page, method: string, path: string, data?: unknown, opts: { direct?: boolean } = {}): Promise<{ status: number; body: T }> {
  const csrf = (await page.context().cookies()).find((c) => c.name === "aurora_csrf")?.value ?? "";
  // `direct` bypasses the Next rewrite proxy (30 s upstream timeout) and talks to the API itself (cookies are host-scoped, not port-scoped).
  const origin = opts.direct ? (process.env.AURORA_API_ORIGIN ?? "http://127.0.0.1:8000") : new URL(page.url() === "about:blank" ? "http://127.0.0.1:3001" : page.url()).origin;
  const res = await page.context().request.fetch(`${origin}/api/v1${path}`, {
    method, data, headers: { "X-CSRF-Token": csrf, "Content-Type": "application/json" },
  });
  const text = await res.text();
  let body: unknown = text;
  try { body = JSON.parse(text); } catch { /* non-JSON */ }
  return { status: res.status(), body: body as T };
}

export interface Creds { email: string; password: string }

/** Owner provisions a user with explicit-permission built-in roles (e.g. "admin"), then the page signs in as that user. */
export async function signInAsRole(page: Page, roles: string[]): Promise<Creds> {
  await signInOwner(page);
  const email = `adm-${roles.join("-")}-${uid()}@example.com`;
  const password = `Adm-${uid()}-${uid()}-pw!`;
  const res = await apiCall(page, "POST", "/users", { email, password, display_name: `Admin e2e ${roles.join("+")}`, roles });
  if (res.status >= 300) throw new Error(`user create failed: ${res.status} ${JSON.stringify(res.body)}`);
  await page.context().clearCookies();
  await signIn(page, email, password);
  await expect(page).not.toHaveURL(/\/login/);
  return { email, password };
}
