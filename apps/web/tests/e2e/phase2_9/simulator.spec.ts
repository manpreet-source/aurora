import { expect, test } from "@playwright/test";
import { loginAsRole, login, openPage, uid, watch } from "./helpers";

// Independent of the parent config (60 s default): real flows through the task engine can take longer.
test.describe.configure({ timeout: 90_000 });

test.describe("/simulator", () => {
  test("build a scenario, save and run; output is labelled a model, not reality (admin role, explicit permissions)", async ({ page }) => {
    await loginAsRole(page, ["admin"]);
    const issues = watch(page);
    await openPage(page, "simulator", "Reality Simulator");
    await expect(page.getByText("simulation only").first()).toBeVisible();
    // Real capability reporting: domains that need external engines say so.
    await expect(page.getByText(/mujoco: unavailable/i)).toBeVisible();

    const name = `E2E growth ${uid()}`;
    await page.getByLabel("Scenario name").fill(name);
    await page.getByLabel("Validation notes (required)").fill("Compare final balance against the closed-form compound-interest value.");
    await page.getByRole("button", { name: "Validate" }).click();
    await page.getByLabel("Seed").fill("42");
    await page.getByRole("button", { name: "Save and run" }).click();

    // Switches to Results; run finishes through the task engine.
    await expect(page.getByText(/not measurements and not predictions of real events/i)).toBeVisible({ timeout: 30_000 });
    await expect(page.getByText("succeeded", { exact: true }).first()).toBeVisible({ timeout: 60_000 });
    await expect(page.getByText("Assumptions panel")).toBeVisible();
    await expect(page.getByText(/seed 42/)).toBeVisible();
    await page.waitForLoadState("networkidle");

    // History lists the real run.
    await page.getByRole("tab", { name: "History" }).click();
    await expect(page.getByRole("cell", { name: /economics\.compound_growth/ }).first()).toBeVisible();
    await page.getByRole("tab", { name: "Scenarios" }).click();
    await expect(page.getByRole("tabpanel").getByText(name).first()).toBeVisible();
    expect(issues, issues.join("\n")).toEqual([]);
  });

  test("owner (wildcard '*') can save and run a scenario", async ({ page }) => {
    // KNOWN DEFECT (apps/web/features/simulator/SimulatorApp.tsx): `perms.has("sim:run")` ignores the owner wildcard '*',
    // so Save/Run are disabled for the owner. Remove test.fail() once the page honours '*'.
    test.fail(true, "simulator canRun ignores the '*' permission");
    await login(page);
    await openPage(page, "simulator", "Reality Simulator");
    await expect(page.getByRole("button", { name: "Save and run" })).toBeEnabled({ timeout: 5_000 });
  });

  test("compare tab and scenario search load real state", async ({ page }) => {
    await login(page);
    const issues = watch(page);
    await openPage(page, "simulator", "Reality Simulator");
    await page.getByRole("tab", { name: "Compare" }).click();
    await page.waitForLoadState("networkidle");
    expect(issues, issues.join("\n")).toEqual([]);
  });
});
