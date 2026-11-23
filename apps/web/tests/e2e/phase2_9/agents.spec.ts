import { expect, test } from "@playwright/test";
import { login, openPage, uid, watch } from "./helpers";

// Independent of the parent config (60 s default): real flows through the task engine can take longer.
test.describe.configure({ timeout: 90_000 });

test.describe("/agents", () => {
  test("create an agent from a template: starts as a draft, can be enabled", async ({ page }) => {
    await login(page);
    const issues = watch(page);
    await openPage(page, "agents", "Agent Network");

    await page.getByRole("button", { name: "New agent" }).click();
    const dialog = page.getByRole("dialog");
    const key = `e2e_${uid()}`;
    await dialog.getByLabel("Agent key").fill(key);
    await dialog.getByRole("button", { name: "Create from template" }).click();

    // New agents are drafts; nothing is enabled implicitly.
    const row = page.getByRole("list", { name: "Agents" }).getByRole("button").filter({ hasText: key });
    await expect(row).toBeVisible();
    await expect(row).toContainText(/draft/i);
    await page.getByRole("button", { name: "Enable", exact: true }).click();
    await expect(page.getByRole("button", { name: "Disable", exact: true })).toBeVisible();
    await expect(row).toContainText(/enabled/i);
    await page.waitForLoadState("networkidle");
    expect(issues, issues.join("\n")).toEqual([]);
  });

  test("seed roster, enable a roster agent, run a bounded task; result is labelled simulated", async ({ page }) => {
    await login(page);
    const issues = watch(page);
    await openPage(page, "agents", "Agent Network");

    const seed = page.getByRole("button", { name: "Seed roster" });
    if (await seed.isVisible()) {
      await seed.click();
      await expect(seed).toBeHidden();
    }
    const list = page.getByRole("list", { name: "Agents" });
    const roster = list.getByRole("button").filter({ hasText: "roster" });
    await expect(roster.first()).toBeVisible();
    expect(await roster.count()).toBeGreaterThanOrEqual(12);

    // A worker agent (the supervisor/planner need a real LLM to produce plans; the fallback model cannot).
    await roster.filter({ hasText: /reasoning ·/ }).click();
    const enable = page.getByRole("button", { name: "Enable", exact: true });
    if (await enable.isVisible()) await enable.click();
    await expect(page.getByRole("button", { name: "Disable", exact: true })).toBeVisible();

    await page.getByRole("tablist", { name: "Agent sections" }).getByRole("tab", { name: "Assign task" }).click();
    await page.getByLabel(/^Task for/).fill("Summarise what an agent registry is in one sentence.");
    await page.getByRole("button", { name: "Run agent" }).click();
    const result = page.getByRole("status").filter({ hasText: "Tool calls" });
    await expect(result).toBeVisible({ timeout: 60_000 });
    // Honesty: the deterministic local fallback is not an LLM and must be labelled.
    await expect(result.getByText(/simulated/i).first()).toBeVisible();
    await expect(result).toContainText("succeeded");
    await expect(result).toContainText(/not an LLM/i);
    await expect(result.getByText("Confidence", { exact: true })).toBeVisible();
    await page.waitForLoadState("networkidle");
    expect(issues, issues.join("\n")).toEqual([]);
  });

  test("tabs: assign task, runs, performance, collaboration render real states", async ({ page }) => {
    await login(page);
    const issues = watch(page);
    await openPage(page, "agents", "Agent Network");
    const top = page.getByRole("tablist", { name: "Agent network sections" });
    for (const name of ["Assign task", "Runs & delegation", "Performance", "Collaboration"]) {
      await top.getByRole("tab", { name }).click();
      await expect(top.getByRole("tab", { name })).toHaveAttribute("aria-selected", "true");
      await page.waitForLoadState("networkidle");
    }
    expect(issues, issues.join("\n")).toEqual([]);
  });
});
