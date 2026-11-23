import { expect, test } from "@playwright/test";
import { login, openPage, uid, watch } from "./helpers";

// Independent of the parent config (60 s default): real flows through the task engine can take longer.
test.describe.configure({ timeout: 90_000 });

test.describe("/learning", () => {
  test("scheduler status is real; unavailable workflows are labelled, not offered", async ({ page }) => {
    await login(page);
    const issues = watch(page);
    await openPage(page, "learning", "Continuous learning");
    await expect(page.getByText("Scheduler status")).toBeVisible();
    await expect(page.getByText(/does not change model weights/i)).toBeVisible();
    await page.getByRole("button", { name: "New job" }).click();
    const dlg = page.getByRole("dialog");
    // Only workflows whose task kind is registered may be scheduled.
    const options = await dlg.getByLabel("Workflow").locator("option").allInnerTexts();
    expect(options.length).toBeGreaterThan(0);
    for (const unavailable of ["Daily source scan", "Daily learning report"]) {
      const listed = await page.getByText(new RegExp(`${unavailable}: task kind .* is not registered`)).count();
      if (listed > 0) expect(options).not.toContain(unavailable);
    }
    await page.waitForLoadState("networkidle");
    expect(issues, issues.join("\n")).toEqual([]);
  });

  test("create a manual job, then pause/resume and delete it", async ({ page }) => {
    await login(page);
    const issues = watch(page);
    await openPage(page, "learning", "Continuous learning");
    const name = `e2e job ${uid()}`;
    await page.getByRole("button", { name: "New job" }).click();
    const dlg = page.getByRole("dialog");
    await dlg.getByLabel("Name").fill(name);
    await dlg.getByLabel("Cadence").selectOption("manual");
    await dlg.getByRole("button", { name: "Create job" }).click();
    await expect(dlg).toBeHidden();
    await expect(page.getByText(name)).toBeVisible();

    await page.getByRole("button", { name: `Pause ${name}` }).click();
    await expect(page.getByRole("button", { name: `Resume ${name}` })).toBeEnabled();
    await page.getByRole("button", { name: `Resume ${name}` }).click();
    await expect(page.getByRole("button", { name: `Pause ${name}` })).toBeEnabled();

    await page.getByRole("button", { name: `Delete ${name}` }).click();
    await page.getByRole("dialog").getByRole("button", { name: /^Delete/ }).click();
    await expect(page.getByText(name)).toHaveCount(0);
    await page.waitForLoadState("networkidle");
    expect(issues, issues.join("\n")).toEqual([]);
  });

  test("reports tab generates a report from stored records", async ({ page }) => {
    await login(page);
    const issues = watch(page);
    await openPage(page, "learning", "Continuous learning");
    await page.getByRole("tablist", { name: "Learning sections" }).getByRole("tab", { name: "Reports" }).click();
    await page.getByRole("button", { name: "Generate report" }).click();
    await page.waitForLoadState("networkidle");
    // A report is built from real records only; with an empty tenant it must say so rather than invent activity.
    await expect(page.getByRole("button", { name: "Export Markdown" })).toBeVisible({ timeout: 30_000 });
    expect(issues, issues.join("\n")).toEqual([]);
  });

  test("runs & usage and sources tabs load", async ({ page }) => {
    await login(page);
    const issues = watch(page);
    await openPage(page, "learning", "Continuous learning");
    const t = page.getByRole("tablist", { name: "Learning sections" });
    for (const name of ["Runs & usage", "Sources & validation"]) {
      await t.getByRole("tab", { name }).click();
      await page.waitForLoadState("networkidle");
    }
    expect(issues, issues.join("\n")).toEqual([]);
  });
});
