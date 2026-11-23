import { expect, type APIRequestContext, type Page } from "@playwright/test";

export { EMAIL, PASSWORD, login } from "../helpers";

export const uid = (): string => Math.random().toString(36).slice(2, 8);

/** Console errors, uncaught page errors and 5xx responses (4xx are asserted explicitly where expected). */
export function watch(page: Page): string[] {
  const issues: string[] = [];
  page.on("console", (m) => {
    if (m.type() === "error") issues.push(`console: ${m.text()}`);
  });
  page.on("pageerror", (e) => issues.push(`pageerror: ${e.message}`));
  page.on("response", (r) => {
    if (r.status() >= 500) issues.push(`http ${r.status()} ${r.url()}`);
  });
  return issues;
}

/** Authenticated API calls with the browser session (cookie + CSRF double-submit). Used only for test set-up/assertions. */
export async function apiCall<T = unknown>(
  page: Page,
  method: "GET" | "POST" | "PUT" | "PATCH" | "DELETE",
  path: string,
  data?: unknown,
): Promise<{ status: number; body: T }> {
  const ctx: APIRequestContext = page.context().request;
  const csrf = (await page.context().cookies()).find((c) => c.name === "aurora_csrf")?.value ?? "";
  const base = new URL(page.url() === "about:blank" ? "http://127.0.0.1:3000" : page.url()).origin;
  const res = await ctx.fetch(`${base}/api/v1${path}`, {
    method,
    data,
    headers: { "X-CSRF-Token": csrf, "Content-Type": "application/json" },
  });
  const text = await res.text();
  let body: unknown = text;
  try {
    body = JSON.parse(text);
  } catch {
    /* non-JSON body */
  }
  return { status: res.status(), body: body as T };
}

/** Open a route, wait for the shell + a heading, and let initial data requests settle. */
export async function openPage(page: Page, slug: string, heading: RegExp | string): Promise<void> {
  await page.goto(`/${slug}`);
  await expect(page.getByRole("heading", { level: 1, name: heading })).toBeVisible();
  await page.waitForLoadState("networkidle");
}

export async function tab(page: Page, name: string | RegExp): Promise<void> {
  await page.getByRole("tab", { name }).click();
}

export const PLANNED_COPY = /Designed, not built|Open research question\. No implementation exists/;

/**
 * Real set-up for observation-driven flows: submit a genuine `system.noop` task that fails deliberately at step 1
 * (its documented test input) and wait until the task engine records it as failed. The self-improvement scan reads
 * exactly these stored task records. Nothing is fabricated.
 */
export async function createRealFailedTask(page: Page): Promise<string> {
  const created = await apiCall<{ id: string }>(page, "POST", "/tasks", {
    kind: "system.noop",
    title: `e2e deliberate failure ${uid()}`,
    input: { steps: 2, fail_at_step: 1 },
  });
  if (created.status >= 300) throw new Error(`task create failed: ${created.status} ${JSON.stringify(created.body)}`);
  const id = created.body.id;
  for (let i = 0; i < 60; i++) {
    const t = await apiCall<{ status: string }>(page, "GET", `/tasks/${id}`);
    if (t.body.status === "failed") return id;
    if (["succeeded", "cancelled"].includes(t.body.status)) throw new Error(`task ended ${t.body.status}, expected failed`);
    await new Promise((r) => setTimeout(r, 500));
  }
  throw new Error("task did not reach failed within 30s");
}

export interface Creds {
  email: string;
  password: string;
}

/**
 * Create a user holding a built-in role with EXPLICIT permissions (e.g. "admin", "operator"), not the owner wildcard `*`.
 * Several pages check permissions with `Set.has(name)` and so do not treat the owner's `*` as granting anything; a
 * user with explicit permissions exercises the same pages the way the RBAC catalogue intends. Call while signed in as owner.
 */
export async function createUserWithRoles(page: Page, roles: string[]): Promise<Creds> {
  const email = `e2e-${roles.join("-")}-${uid()}@example.com`;
  const password = `E2e-${uid()}-${uid()}-pw!`;
  const res = await apiCall(page, "POST", "/users", { email, password, display_name: `E2E ${roles.join("+")}`, roles });
  if (res.status >= 300) throw new Error(`user create failed: ${res.status} ${JSON.stringify(res.body)}`);
  return { email, password };
}

/** Sign in as another user in a fresh browser context (own cookies), returning its page. */
export async function loginAs(page: Page, c: Creds): Promise<void> {
  await page.context().clearCookies();
  await page.goto("/login");
  await page.getByLabel("Email").fill(c.email);
  await page.getByLabel("Password").fill(c.password);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page).toHaveURL(/\/overview/);
}

/** Owner signs in, provisions a user with the given roles, then the page is switched to that user. */
export async function loginAsRole(page: Page, roles: string[]): Promise<Creds> {
  const { login } = await import("../helpers");
  await login(page);
  const c = await createUserWithRoles(page, roles);
  await loginAs(page, c);
  return c;
}
