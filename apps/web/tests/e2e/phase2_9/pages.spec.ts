import { expect, test } from "@playwright/test";
import { PLANNED_COPY, login, watch } from "./helpers";
import { ROUTES } from "../helpers";

// Independent of the parent config (60 s default): real flows through the task engine can take longer.
test.describe.configure({ timeout: 90_000 });

const NEW_REAL = ["agents", "research", "learning", "self-improvement", "experiments", "simulator", "innovation", "quantum", "cognitive", "robotics"] as const;

/** Slugs excluded from the "has controls" checks run as the owner (none: the former /innovation wildcard defect is fixed). */
const OWNER_BLOCKED = new Set<string>();

const VIEWPORTS = {
  mobile: { width: 375, height: 812 },
  tablet: { width: 768, height: 1024 },
  desktop: { width: 1440, height: 900 },
} as const;

test.describe("all 18 routes", () => {
  test("each route renders, has one h1, and logs no console/page errors or 5xx", async ({ page }) => {
    await login(page);
    const issues = watch(page);
    const problems: string[] = [];
    for (const slug of ROUTES) {
      issues.length = 0;
      await page.goto(`/${slug}`);
      await page.waitForLoadState("networkidle");
      const h1 = await page.getByRole("heading", { level: 1 }).count();
      if (h1 !== 1) problems.push(`/${slug}: expected exactly one h1, found ${h1}`);
      if (issues.length) problems.push(`/${slug}: ${issues.join(" | ")}`);
    }
    expect(problems, problems.join("\n")).toEqual([]);
  });

  test("the 10 formerly-planned pages are real: no 'planned/research' status placeholder is rendered", async ({ page }) => {
    await login(page);
    for (const slug of NEW_REAL) {
      await page.goto(`/${slug}`);
      await page.waitForLoadState("networkidle");
      await expect(page.locator("#main"), `/${slug} still renders the status placeholder`).not.toContainText(PLANNED_COPY);
      if (OWNER_BLOCKED.has(slug)) continue;
      // A real page has at least one interactive control (tab, button, input or select) beyond the shell.
      const controls = await page.locator("#main").locator("button, input, select, textarea, [role=tab]").count();
      expect(controls, `/${slug} has no interactive control`).toBeGreaterThan(0);
    }
  });

  test("sidebar badges do not call implemented pages 'planned' or 'research'", async ({ page }) => {
    // KNOWN DEFECT (shell owner: components/shell/Sidebar + lib nav config): the 10 pages are implemented but the sidebar
    // still shows PLANNED / RESEARCH badges next to them (visible on every page). Remove test.fail() once the badges
    // are driven by the real module status.
    test.fail(true, "sidebar still labels implemented pages PLANNED/RESEARCH");
    await login(page);
    const nav = page.getByRole("navigation", { name: "Primary" });
    for (const label of ["Agents", "Research", "Experiments", "Simulator"]) {
      const link = nav.getByRole("link", { name: new RegExp(`^${label}`) });
      await expect(link).not.toContainText(/planned/i, { timeout: 3_000 });
    }
  });
});

test.describe("responsive: no horizontal page scroll on any of the 18 routes", () => {
  for (const [name, size] of Object.entries(VIEWPORTS)) {
    test(`${name} ${size.width}x${size.height}`, async ({ page }) => {
      test.setTimeout(180_000);
      await page.setViewportSize(size);
      await login(page);
      const issues = watch(page);
      const problems: string[] = [];
      for (const slug of ROUTES) {
        issues.length = 0;
        await page.goto(`/${slug}`);
        await page.waitForLoadState("networkidle");
        const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
        if (overflow > 1) problems.push(`/${slug}: horizontal overflow ${overflow}px`);
        if (issues.length) problems.push(`/${slug}: ${issues.join(" | ")}`);
      }
      expect(problems, problems.join("\n")).toEqual([]);
    });
  }
});

test.describe("keyboard", () => {
  test("every new page: Tab reaches an interactive element inside the page content", async ({ page }) => {
    await login(page);
    const problems: string[] = [];
    for (const slug of NEW_REAL.filter((s) => !OWNER_BLOCKED.has(s))) {
      await page.goto(`/${slug}`);
      await page.waitForLoadState("networkidle");
      let reached = false;
      for (let i = 0; i < 60 && !reached; i++) {
        await page.keyboard.press("Tab");
        reached = await page.evaluate(() => {
          const el = document.activeElement;
          return !!el && !!el.closest("#main") && el !== document.body;
        });
      }
      if (!reached) problems.push(`/${slug}: no focusable control inside #main within 60 Tab presses`);
    }
    expect(problems, problems.join("\n")).toEqual([]);
  });
});
