import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";
import { APP_ROUTES, PUBLIC_ROUTES } from "./routes";

const EMAIL = process.env.A11Y_EMAIL;
const PASSWORD = process.env.A11Y_PASSWORD;
const TAGS = ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa", "best-practice"];

async function audit(page: Page, path: string) {
  await page.goto(path, { waitUntil: "networkidle" });
  const r = await new AxeBuilder({ page }).withTags(TAGS).analyze();
  const lines = r.violations.map(
    (v) => `[${v.impact}] ${v.id} (${v.nodes.length}): ${v.help}\n    ` + v.nodes.slice(0, 5).map((n) => n.target.join(" ") + " :: " + n.html.slice(0, 400)).join("\n    "),
  );
  expect(lines, `axe violations on ${path}:\n${lines.join("\n")}`).toEqual([]);
}

for (const motion of ["no-preference", "reduce"] as const) {
  test.describe(`public routes, motion=${motion}`, () => {
    test.use({ reducedMotion: motion });
    for (const r of PUBLIC_ROUTES) test(`axe ${r}`, async ({ page }) => audit(page, r));
  });
}

test.describe("authenticated routes", () => {
  test.skip(!EMAIL || !PASSWORD, "A11Y_EMAIL/A11Y_PASSWORD not set: authenticated routes NOT audited (unverified)");
  test.beforeEach(async ({ page }) => {
    await page.goto("/login");
    await page.fill("#email", EMAIL!);
    await page.fill("#password", PASSWORD!);
    await page.locator("form button[type=submit]").click();
    await page.waitForURL((u) => !u.pathname.startsWith("/login"));
  });
  for (const motion of ["no-preference", "reduce"] as const) {
    test.describe(`motion=${motion}`, () => {
      test.use({ reducedMotion: motion });
      for (const r of APP_ROUTES) test(`axe ${r}`, async ({ page }) => audit(page, r));
    });
  }
});

test("reduced motion: no running CSS animations on the login page", async ({ browser }) => {
  const ctx = await browser.newContext({ reducedMotion: "reduce" });
  const page = await ctx.newPage();
  await page.goto("/login", { waitUntil: "networkidle" });
  const running = await page.evaluate(() =>
    document.getAnimations().filter((a) => {
      const t = a.effect?.getComputedTiming();
      return a.playState === "running" && (t?.iterations === Infinity || (t?.activeDuration as number) > 10);
    }).map((a) => (a as CSSAnimation).animationName ?? a.id),
  );
  expect(running).toEqual([]);
  await ctx.close();
});
