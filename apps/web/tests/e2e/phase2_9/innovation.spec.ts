import { expect, test } from "@playwright/test";
import { login, loginAsRole, openPage, uid, watch } from "./helpers";

// Independent of the parent config (60 s default): real flows through the task engine can take longer.
test.describe.configure({ timeout: 90_000 });

test.describe("/innovation", () => {
  test("owner (wildcard '*') sees the lab, not 'not available to your role'", async ({ page }) => {
    // Regression test: `has()` in features/innovation/util.ts used to ignore the owner wildcard '*'.
    await login(page);
    await openPage(page, "innovation", "Innovation Lab");
    await expect(page.getByText("Innovation is not available to your role")).toHaveCount(0, { timeout: 5_000 });
  });

  test("capture an idea, add a code artifact; sandbox runs are gated by stage and by an exact-run approval (admin role)", async ({ page }) => {
    await loginAsRole(page, ["admin"]);
    const issues = watch(page);
    await openPage(page, "innovation", "Innovation Lab");
    const title = `E2E idea ${uid()}`;

    await page.getByRole("button", { name: "New idea" }).first().click();
    const dlg = page.getByRole("dialog");
    await dlg.getByLabel("Title").fill(title);
    await dlg.getByLabel("Description").fill("A tiny arithmetic prototype used to test the sandbox gates.");
    await dlg.getByRole("button", { name: "Create idea" }).click();
    await expect(page.getByRole("heading", { name: title }).first()).toBeVisible();

    await page.getByRole("tab", { name: /^Artifacts/ }).click();
    await page.getByLabel("Kind").selectOption("code");
    await page.getByLabel("Name").fill("main.py");
    await page.getByLabel("Language (optional)").fill("python");
    await page.getByLabel("Content").fill("print(6 * 7)\n");
    await page.getByRole("button", { name: "Add artifact" }).click();
    await expect(page.getByRole("tab", { name: "Artifacts (1)" })).toBeVisible();

    await page.getByRole("tab", { name: /^Sandbox runs/ }).click();
    // Capabilities are reported as they are on this host: best-effort subprocess, container unavailable, never a security boundary.
    await expect(page.getByText(/NOT a security boundary/)).toBeVisible();
    await expect(page.getByText("container: unavailable")).toBeVisible();

    // 1) At stage "idea" the server refuses and nothing runs.
    await page.getByRole("button", { name: "Run in sandbox" }).click();
    await expect(page.getByText(/only allowed at stages prototype\/testing/i).first()).toBeVisible({ timeout: 30_000 });
    await expect(page.getByRole("tab", { name: "Sandbox runs (0)" })).toBeVisible();

    // 2) At stage "prototype" an approval bound to this exact run is still required (no self-approval, no blanket allow).
    await page.getByRole("tab", { name: "Overview" }).click();
    await page.getByLabel("Move to").selectOption("prototype");
    await page.getByRole("button", { name: "Advance" }).click();
    await expect(page.getByText(/prototype/i).first()).toBeVisible();
    await page.getByRole("tab", { name: /^Sandbox runs/ }).click();
    await page.getByRole("button", { name: "Run in sandbox" }).click();
    await expect(page.getByText(/approval/i).first()).toBeVisible({ timeout: 30_000 });
    await expect(page.getByRole("tab", { name: "Sandbox runs (0)" })).toBeVisible();
    await page.getByLabel("Isolation").selectOption("strict");
    await expect(page.getByText(/Strict is refused when the backend cannot guarantee/)).toBeVisible();

    // Expected, displayed refusals (409/403) are not app errors; anything else is.
    const unexpected = issues.filter((m) => !/status of (403|409|428)/.test(m));
    expect(unexpected, unexpected.join("\n")).toEqual([]);
  });

  test("an idea cannot skip lifecycle stages", async ({ page }) => {
    await loginAsRole(page, ["admin"]);
    await openPage(page, "innovation", "Innovation Lab");
    await page.getByRole("button", { name: "New idea" }).first().click();
    const title = `E2E stages ${uid()}`;
    await page.getByRole("dialog").getByLabel("Title").fill(title);
    await page.getByRole("dialog").getByLabel("Description").fill("Lifecycle order is enforced by the server.");
    await page.getByRole("dialog").getByRole("button", { name: "Create idea" }).click();
    await expect(page.getByRole("heading", { name: title }).first()).toBeVisible();
    // Try to jump from "idea" straight to "evaluation": the server refuses and the stage does not change.
    await page.getByLabel("Move to").selectOption("evaluation");
    await page.getByRole("button", { name: "Advance" }).click();
    await expect(page.getByText(/cannot be skipped or reversed|skipp/i).first()).toBeVisible({ timeout: 15_000 });
  });
});
