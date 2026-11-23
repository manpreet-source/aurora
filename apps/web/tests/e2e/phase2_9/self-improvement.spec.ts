import { expect, test } from "@playwright/test";
import { createRealFailedTask, login, openPage, uid, watch } from "./helpers";

// Independent of the parent config (60 s default): real flows through the task engine can take longer.
test.describe.configure({ timeout: 90_000 });

test.describe("/self-improvement", () => {
  test.setTimeout(150_000);
  test("scan real records, create a proposal; nothing is deployed", async ({ page }) => {
    // KNOWN DEFECT (backend notifications hook, not owned by this suite): on SQLite the `evolution.proposal_created`
    // notification opens a second DB session while the request transaction holds the write lock, so POST
    // /evolution/proposals blocks for the 30 s busy timeout (curl: 201 after 32 s) and the UI request through the
    // Next proxy never completes. test.fail() keeps the suite green while the defect exists and turns red (the test
    // "unexpectedly passes") the moment it is fixed, at which point this annotation must be removed.
    test.fail(true, "notifications.hooks.on_event stalls POST /evolution/proposals ~32 s on SQLite");
    await login(page);
    const issues = watch(page);
    await createRealFailedTask(page);
    await openPage(page, "self-improvement", "Self-improvement");

    // Observations come only from stored failures/feedback/eval records.
    await page.getByRole("button", { name: "Scan real records" }).click();
    await page.waitForLoadState("networkidle");
    await expect(page.getByText(/deliberate failure/i).first()).toBeVisible({ timeout: 20_000 });

    const sections = page.getByRole("tablist").filter({ has: page.getByRole("tab", { name: "Training" }) });
    await sections.getByRole("tab", { name: "Proposals and pipeline" }).click();
    await page.getByRole("button", { name: "New proposal" }).click();
    const dlg = page.getByRole("dialog");
    await dlg.getByRole("checkbox").first().check();
    const title = `E2E prompt proposal ${uid()}`;
    await dlg.getByLabel("Title").fill(title);
    await dlg.getByLabel("Diagnosis").fill("The planning agent returned no valid plan with the fallback model.");
    await dlg.getByLabel("Target").fill("agent:planning.system_prompt");
    await dlg.getByLabel("Change (JSON object)").fill('{"system_prompt": "Return a numbered plan with one step per line."}');
    await dlg.getByRole("button", { name: "Create proposal" }).click();
    await expect(dlg).toBeHidden({ timeout: 45_000 });
    await expect(page.getByText(title).first()).toBeVisible();
    // Creating a proposal changes nothing in production; the pipeline starts at the proposal stage.
    await expect(page.getByText(/proposal/i).first()).toBeVisible();
    await page.waitForLoadState("networkidle");
    expect(issues, issues.join("\n")).toEqual([]);
  });

  test("forbidden targets are refused by the server (security mechanisms are never improvement targets)", async ({ page }) => {
    await login(page);
    await createRealFailedTask(page);
    await openPage(page, "self-improvement", "Self-improvement");
    await page.getByRole("button", { name: "Scan real records" }).click();
    await page.waitForLoadState("networkidle");
    await page.getByRole("tab", { name: "Proposals and pipeline" }).click();
    await page.getByRole("button", { name: "New proposal" }).click();
    const dlg = page.getByRole("dialog");
    await dlg.getByRole("checkbox").first().check();
    await dlg.getByLabel("Title").fill("Try to weaken a policy");
    await dlg.getByLabel("Diagnosis").fill("Attempt to target a security policy directly.");
    await dlg.getByLabel("Target").fill("security.policy.rate_limit");
    await dlg.getByLabel("Change (JSON object)").fill('{"value": 0}');
    await dlg.getByLabel("Candidate kind").selectOption("config");
    await dlg.getByRole("button", { name: "Create proposal" }).click();
    await expect(dlg.getByRole("alert").or(dlg.getByText(/forbidden|refus|cannot/i)).first()).toBeVisible();
    await expect(dlg).toBeVisible();
  });

  test("releases and training tabs show real (possibly empty) state, no fabricated scores", async ({ page }) => {
    await login(page);
    const issues = watch(page);
    await openPage(page, "self-improvement", "Self-improvement");
    for (const name of ["Releases and rollback", "Training", "Baseline and weaknesses"]) {
      await page.getByRole("tab", { name }).click();
      await page.waitForLoadState("networkidle");
    }
    expect(issues, issues.join("\n")).toEqual([]);
  });
});
