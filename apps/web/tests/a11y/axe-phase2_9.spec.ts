/**
 * axe audit of the Phase 2-9 pages in their interactive states (tabs, open dialogs, rendered results), on top of the
 * plain route audit in axe.spec.ts. Needs the full stack and A11Y_EMAIL / A11Y_PASSWORD (otherwise skipped, "unverified").
 * Run: npx playwright test -c playwright.phase2_9.config.ts
 */
import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";

const EMAIL = process.env.A11Y_EMAIL;
const PASSWORD = process.env.A11Y_PASSWORD;
const TAGS = ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa", "best-practice"];

async function signIn(page: Page, email: string, password: string): Promise<void> {
  await page.goto("/login");
  await page.fill("#email", email);
  await page.fill("#password", password);
  await page.locator("form button[type=submit]").click();
  await page.waitForURL((u) => !u.pathname.startsWith("/login"));
}

async function api(page: Page, method: string, path: string, data?: unknown): Promise<{ status: number; body: any }> {
  const csrf = (await page.context().cookies()).find((c) => c.name === "aurora_csrf")?.value ?? "";
  const res = await page.context().request.fetch(`/api/v1${path}`, {
    method,
    data,
    headers: { "X-CSRF-Token": csrf, "Content-Type": "application/json" },
  });
  const text = await res.text();
  let body: unknown = text;
  try { body = JSON.parse(text); } catch { /* non-JSON */ }
  return { status: res.status(), body };
}

async function audit(page: Page, label: string): Promise<void> {
  await page.waitForLoadState("networkidle");
  const r = await new AxeBuilder({ page }).withTags(TAGS).analyze();
  const lines = r.violations.map(
    (v) => `[${v.impact}] ${v.id} (${v.nodes.length}): ${v.help}\n    ` + v.nodes.slice(0, 5).map((n) => n.target.join(" ")).join("\n    "),
  );
  // Soft: audit every state of the page even when an earlier one has violations.
  expect.soft(lines, `axe violations in state "${label}":\n${lines.join("\n")}`).toEqual([]);
}

async function tabs(page: Page, listName: string | RegExp, label: string): Promise<void> {
  const list = page.getByRole("tablist", { name: listName });
  await expect(list).toBeVisible();
  const names = await list.getByRole("tab").allInnerTexts();
  expect(names.length, `tabs found in "${label}"`).toBeGreaterThan(1);
  for (const name of names) {
    await list.getByRole("tab", { name, exact: true }).click();
    await audit(page, `${label} / tab ${name}`);
  }
}

test.describe("Phase 2-9 pages: interactive states", () => {
  test.skip(!EMAIL || !PASSWORD, "A11Y_EMAIL/A11Y_PASSWORD not set: NOT audited (unverified)");
  test.beforeEach(async ({ page }) => signIn(page, EMAIL!, PASSWORD!));

  test("/agents: tabs and the new-agent dialog", async ({ page }) => {
    await page.goto("/agents");
    await tabs(page, "Agent network sections", "agents");
    await page.getByRole("tab", { name: "Agents", exact: true }).click();
    await page.getByRole("button", { name: "New agent" }).click();
    await audit(page, "agents / new agent dialog");
  });

  test("/research: project workspace tabs and dialogs", async ({ page }) => {
    const created = await api(page, "POST", "/research/projects", { title: `a11y project ${Date.now()}`, objective: "Accessibility audit fixture." });
    expect(created.status, JSON.stringify(created.body)).toBeLessThan(300);
    await page.goto("/research");
    await audit(page, "research / empty workspace");
    await page.getByRole("button", { name: /a11y project/ }).first().click();
    await tabs(page, "Project sections", "research");
    await page.getByRole("tab", { name: /^Hypotheses/ }).click();
    await page.getByRole("button", { name: "Add hypothesis" }).first().click();
    await audit(page, "research / add hypothesis dialog");
  });

  test("/learning: tabs and the new-job dialog", async ({ page }) => {
    await page.goto("/learning");
    await tabs(page, "Learning sections", "learning");
    await page.getByRole("tab", { name: "Jobs", exact: true }).click();
    await page.getByRole("button", { name: "New job" }).click();
    await audit(page, "learning / new job dialog");
  });

  test("/self-improvement: tabs and the new-proposal dialog", async ({ page }) => {
    await page.goto("/self-improvement");
    for (const name of ["Baseline and weaknesses", "Proposals and pipeline", "Releases and rollback", "Training"]) {
      await page.getByRole("tab", { name }).click();
      await audit(page, `self-improvement / tab ${name}`);
    }
    await page.getByRole("tab", { name: "Proposals and pipeline" }).click();
    await page.getByRole("button", { name: "New proposal" }).click();
    await audit(page, "self-improvement / new proposal dialog");
  });

  test("/experiments: datasets tab and the new-experiment dialog", async ({ page }) => {
    await page.goto("/experiments");
    await audit(page, "experiments / registry");
    await page.getByRole("tab", { name: "Datasets" }).click();
    await audit(page, "experiments / datasets");
    await page.getByRole("button", { name: "New experiment" }).first().click();
    await audit(page, "experiments / new experiment dialog");
  });

  test("/simulator: every tab", async ({ page }) => {
    await page.goto("/simulator");
    await tabs(page, "Simulator sections", "simulator");
  });

  test("/innovation: board and new-idea dialog (explicit-permission admin user)", async ({ page, browser }) => {
    const email = `a11y-admin-${Date.now()}@example.com`;
    const password = `A11y-${Date.now()}-pw-ok!`;
    const made = await api(page, "POST", "/users", { email, password, display_name: "A11y admin", roles: ["admin"] });
    expect(made.status, JSON.stringify(made.body)).toBeLessThan(300);
    const ctx = await browser.newContext();
    const p = await ctx.newPage();
    await signIn(p, email, password);
    await p.goto("/innovation");
    await audit(p, "innovation / board");
    await p.getByRole("button", { name: "New idea" }).first().click();
    await audit(p, "innovation / new idea dialog");
    await ctx.close();
  });

  test("/quantum: loaded circuit with a result, and every tab", async ({ page }) => {
    await page.goto("/quantum");
    await page.getByRole("button", { name: "Bell pair" }).click();
    await page.getByRole("button", { name: "Run simulation" }).click();
    await expect(page.locator("#main")).toContainText("succeeded", { timeout: 60_000 });
    await audit(page, "quantum / result");
    await tabs(page, "Quantum laboratory sections", "quantum");
  });

  test("/cognitive: every tab", async ({ page }) => {
    await page.goto("/cognitive");
    await tabs(page, "Cognitive sections", "cognitive");
  });

  test("/robotics: every tab", async ({ page }) => {
    await page.goto("/robotics");
    await tabs(page, "Robotics sections", "robotics");
  });
});
