import { expect, test } from "@playwright/test";
import { ROUTES, login, watch } from "./helpers";

test.describe("auth", () => {
  test("unauthenticated visit redirects to login", async ({ page }) => {
    await page.goto("/chat");
    await expect(page).toHaveURL(/\/login/);
  });

  test("wrong password shows an error and stays on login", async ({ page }) => {
    await page.goto("/login");
    // Unknown address: never lock out (throttle) the real account.
    await page.getByLabel("Email").fill("nobody-e2e@example.com");
    await page.getByLabel("Password").fill("definitely-wrong-password");
    await page.getByRole("button", { name: "Sign in" }).click();
    // Next.js also renders its own role="alert" route announcer, so target the form error only.
    await expect(page.locator('p[role="alert"]')).toBeVisible();
    await expect(page).toHaveURL(/\/login/);
  });

  test("login succeeds and logout is reachable", async ({ page }) => {
    await login(page);
    await expect(page.getByRole("navigation", { name: "Primary" })).toBeVisible();
  });
});

test.describe("routes", () => {
  for (const slug of ROUTES) {
    test(`/${slug} renders without console errors`, async ({ page }) => {
      await login(page);
      const issues = watch(page);
      await page.goto(`/${slug}`);
      await expect(page.locator("main, [role=main]").first()).toBeVisible();
      await expect(page.getByRole("heading").first()).toBeVisible();
      await page.waitForLoadState("networkidle");
      expect(issues, issues.join("\n")).toEqual([]);
    });
  }
});

test.describe("chat", () => {
  test("send a message and receive a streamed reply", async ({ page }) => {
    await login(page);
    const issues = watch(page);
    await page.goto("/chat");
    const input = page.locator("#chat-input");
    await input.fill("Say hello in one short sentence.");
    await input.press("Enter");
    await expect(page.getByLabel("Your message").first()).toContainText("Say hello");
    const reply = page.getByLabel("Aurora reply").first();
    await expect(reply).toBeVisible({ timeout: 30_000 });
    // Generation must finish (Send re-enabled) with real text and no error banner.
    await expect(page.getByRole("button", { name: "Send" })).toBeVisible({ timeout: 30_000 });
    await expect(page.getByText("Generation failed")).toHaveCount(0);
    expect((await reply.innerText()).trim().length).toBeGreaterThan(0);
    await page.waitForLoadState("networkidle");
    expect(issues, issues.join("\n")).toEqual([]);
  });
});

test.describe("keyboard", () => {
  test("tab reaches primary nav links with a visible focus target", async ({ page }) => {
    await login(page);
    await page.goto("/overview");
    const seen = new Set<string>();
    for (let i = 0; i < 40; i++) {
      await page.keyboard.press("Tab");
      const href = await page.evaluate(() => (document.activeElement as HTMLAnchorElement | null)?.getAttribute("href") ?? "");
      if (href.startsWith("/")) seen.add(href);
    }
    expect([...seen].length).toBeGreaterThanOrEqual(5);
  });

  test("skipping to a nav link with Enter navigates", async ({ page }) => {
    await login(page);
    const link = page.getByRole("navigation", { name: "Primary" }).getByRole("link", { name: "Model Centre" });
    await link.focus();
    await page.keyboard.press("Enter");
    await expect(page).toHaveURL(/\/models/);
  });
});

const VIEWPORTS = {
  mobile: { width: 375, height: 812 },
  tablet: { width: 768, height: 1024 },
  desktop: { width: 1440, height: 900 },
} as const;

test.describe("viewports", () => {
  for (const [name, size] of Object.entries(VIEWPORTS)) {
    for (const slug of ["overview", "chat", "models", "agents", "task-history"]) {
      test(`${name} /${slug}: no horizontal page scroll`, async ({ page }) => {
        await page.setViewportSize(size);
        await login(page);
        const issues = watch(page);
        await page.goto(`/${slug}`);
        await page.waitForLoadState("networkidle");
        const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
        expect(overflow, `horizontal overflow ${overflow}px`).toBeLessThanOrEqual(1);
        expect(issues, issues.join("\n")).toEqual([]);
      });
    }
  }
});
