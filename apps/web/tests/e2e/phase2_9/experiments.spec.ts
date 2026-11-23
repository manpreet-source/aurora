import { expect, test } from "@playwright/test";
import { login, openPage, uid, watch } from "./helpers";

// Independent of the parent config (60 s default): real flows through the task engine can take longer.
test.describe.configure({ timeout: 90_000 });

test.describe("/experiments", () => {
  test("register a simulation experiment, run it, see measured + labelled-simulated results, check reproduction", async ({ page }) => {
    await login(page);
    const issues = watch(page);
    await openPage(page, "experiments", "Experiment Studio");
    const title = `E2E sim experiment ${uid()}`;

    await page.getByRole("button", { name: "New experiment" }).first().click();
    const dlg = page.getByRole("dialog");
    await dlg.getByLabel("Title").fill(title);
    await dlg.getByLabel("Question").fill("Does compound growth with fixed inputs give identical results for the same seed?");
    await dlg.getByLabel("Hypothesis").fill("Yes: the same seed and config reproduce the same series.");
    await dlg.getByLabel("Executor").fill("simulation");
    await dlg.getByLabel("Config (JSON object)").fill('{"domain": "economics.compound_growth", "params": {}}');
    await dlg.getByRole("button", { name: "Register experiment" }).click();
    await expect(dlg).toBeHidden();

    // Registering opens the new experiment.
    await expect(page.getByRole("heading", { name: title })).toBeVisible();
    await expect(page.getByText("No runs yet")).toBeVisible();
    await page.getByRole("button", { name: "New run" }).first().click();
    await page.getByRole("dialog").getByLabel("Seed").fill("7");
    await page.getByRole("dialog").getByRole("button", { name: "Start run" }).click();

    // The run executes through the task engine; the page must show a measured result and say it is simulated.
    await expect(page.getByText(/succeeded/i).first()).toBeVisible({ timeout: 60_000 });
    await expect(page.getByText(/simulated/i).first()).toBeVisible();

    await expect(page.getByText("Results (simulated, not measured on real systems)")).toBeVisible();
    await expect(page.getByText(/"mode":"simulation"/).first()).toBeVisible();
    await page.getByRole("button", { name: "Reproduce" }).click();
    await expect(page.getByText(/succeeded/i).nth(1)).toBeVisible({ timeout: 60_000 });
    await page.getByRole("button", { name: "Check reproduction" }).first().click();
    await expect(page.getByText(/reproducible/i).first()).toBeVisible();
    await expect(page.getByText(/reproduction of/i).first()).toBeVisible();
    await page.waitForLoadState("networkidle");
    expect(issues, issues.join("\n")).toEqual([]);
  });

  test("a manual experiment cannot be run: no result is ever invented", async ({ page }) => {
    await login(page);
    const issues = watch(page);
    await openPage(page, "experiments", "Experiment Studio");
    const title = `E2E manual experiment ${uid()}`;
    await page.getByRole("button", { name: "New experiment" }).first().click();
    const dlg = page.getByRole("dialog");
    await dlg.getByLabel("Title").fill(title);
    await dlg.getByLabel("Question").fill("Is a manual record ever given measured results?");
    await dlg.getByLabel("Hypothesis").fill("No: manual experiments have no executor.");
    await dlg.getByRole("button", { name: "Register experiment" }).click();
    await expect(dlg).toBeHidden();
    // Registering opens the new experiment.
    await expect(page.getByRole("heading", { name: title })).toBeVisible();
    await page.getByRole("button", { name: "New run" }).first().click();
    await page.getByRole("dialog").getByLabel("Seed").fill("1");
    await page.getByRole("dialog").getByRole("button", { name: "Start run" }).click();
    await expect(page.getByRole("dialog").getByRole("alert")).toContainText(/no executor|never recorded/i);
    await page.keyboard.press("Escape");
    await expect(page.getByText(/succeeded/i)).toHaveCount(0);
    // The 409 is an expected, displayed outcome (not a console-level failure of the app).
    const unexpected = issues.filter((m) => !/status of 409/.test(m));
    expect(unexpected, unexpected.join("\n")).toEqual([]);
  });

  test("register a dataset with provenance", async ({ page }) => {
    await login(page);
    const issues = watch(page);
    await openPage(page, "experiments", "Experiment Studio");
    await page.getByRole("tab", { name: "Datasets" }).click();
    await page.getByRole("button", { name: "New dataset" }).click();
    const dlg = page.getByRole("dialog");
    const name = `e2e-dataset-${uid()}`;
    await dlg.getByLabel("Name").fill(name);
    await dlg.getByLabel("License").fill("CC0-1.0");
    await dlg.getByLabel("Source").fill("generated locally for e2e");
    await dlg.getByRole("button", { name: "Register dataset" }).click();
    await expect(page.getByText(name).first()).toBeVisible();
    await page.waitForLoadState("networkidle");
    expect(issues, issues.join("\n")).toEqual([]);
  });
});
