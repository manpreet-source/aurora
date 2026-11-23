import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";
import { SECTIONS, signInAsRole, signInOwner } from "./helpers";

const TAGS = ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa", "best-practice"];

async function audit(page: Page, label: string): Promise<void> {
  await page.waitForLoadState("networkidle");
  // @axe-core/playwright bundles its own playwright-core typings; the Page object is the same at runtime.
  const r = await new AxeBuilder({ page: page as unknown as ConstructorParameters<typeof AxeBuilder>[0]["page"] }).withTags(TAGS).analyze();
  const lines = r.violations.map(
    (v) => `[${v.impact}] ${v.id} (${v.nodes.length}): ${v.help}\n    ` + v.nodes.slice(0, 5).map((n) => n.target.join(" ")).join("\n    "),
  );
  expect.soft(lines, `axe violations in ${label}:\n${lines.join("\n")}`).toEqual([]);
}

for (const motion of ["no-preference", "reduce"] as const) {
  test.describe(`admin axe, motion=${motion}`, () => {
    test.use({ contextOptions: { reducedMotion: motion } });

    test("/login", async ({ page }) => {
      await page.goto("/login");
      await audit(page, "/login");
    });

    test("every console section (explicit-permission admin user)", async ({ page }) => {
      await signInAsRole(page, ["admin"]);
      for (const s of SECTIONS) {
        await page.goto(s.path);
        await expect(page.getByRole("heading", { level: 1, name: s.heading })).toBeVisible();
        await audit(page, s.path);
      }
    });

    test("owner view: the no-access state is accessible too", async ({ page }) => {
      await signInOwner(page);
      for (const s of SECTIONS) {
        await page.goto(s.path);
        await expect(page.getByRole("heading", { level: 1, name: s.heading })).toBeVisible();
        await audit(page, `${s.path} (owner)`);
      }
    });
  });
}

test("admin dialogs: create user, create role and create backup open without violations", async ({ page }) => {
  await signInAsRole(page, ["admin"]);
  await page.goto("/users");
  await page.getByRole("button", { name: "Create user" }).click();
  await audit(page, "/users create-user dialog");
  await page.keyboard.press("Escape");
  await page.goto("/roles");
  await page.getByRole("button", { name: "Create role" }).click();
  await audit(page, "/roles create-role dialog");
  await page.keyboard.press("Escape");
  await page.goto("/backups");
  await page.getByRole("button", { name: "Create backup" }).click();
  await audit(page, "/backups create-backup dialog");
});
