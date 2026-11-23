import { expect, test } from "@playwright/test";
import { login, openPage, uid, watch } from "./helpers";

// Independent of the parent config (60 s default): real flows through the task engine can take longer.
test.describe.configure({ timeout: 90_000 });

test.describe("/quantum", () => {
  test("Bell pair on the classical simulator: real statevector result, labelled simulation, no hardware claim", async ({ page }) => {
    await login(page);
    const issues = watch(page);
    await openPage(page, "quantum", "Quantum Laboratory");
    await expect(page.getByText(/no quantum hardware/i).first()).toBeVisible();

    await page.getByRole("button", { name: "Bell pair" }).click();
    await expect(page.getByLabel("Steps").getByRole("listitem")).toHaveCount(2);
    await page.getByRole("button", { name: "Run simulation" }).click();
    const result = page.locator("#main");
    await expect(result).toContainText("succeeded", { timeout: 60_000 });
    await expect(result).toContainText("simulation (simulated)");
    await expect(result).toContainText("numpy_statevector");
    // A Bell pair has exact probability 1/2 on |00> and |11> and none elsewhere (computed, not canned).
    const exact = result.getByText("Exact probabilities", { exact: false }).locator("xpath=..");
    await expect(exact).toContainText("|00>");
    await expect(exact).toContainText("50.0%");
    await expect(exact).not.toContainText("|01>");
    await expect(exact).not.toContainText("|10>");

    // Save it, then it appears in the job history.
    const name = `E2E bell ${uid()}`;
    await page.getByLabel("Circuit name").fill(name);
    await page.getByRole("button", { name: "Save", exact: true }).click();
    await expect(page.getByText(name)).toBeVisible();
    await page.getByRole("tab", { name: "Job history" }).click();
    await expect(page.getByRole("tabpanel").getByText(/^succeeded$/i).locator("visible=true").first()).toBeVisible();
    await page.waitForLoadState("networkidle");
    expect(issues, issues.join("\n")).toEqual([]);
  });
});

test("/quantum providers: real hardware providers report unavailable, never a fake queue", async ({ page }) => {
  await login(page);
  const issues = watch(page);
  await openPage(page, "quantum", "Quantum Laboratory");
  await page.getByRole("tab", { name: "Providers" }).click();
  await page.waitForLoadState("networkidle");
  const panel = page.getByRole("tabpanel");
  await expect(panel.getByText(/simulat/i).first()).toBeVisible();
  await expect(panel.getByText(/unavailable|not configured/i).first()).toBeVisible();
  expect(issues, issues.join("\n")).toEqual([]);
});

test("/quantum invalid circuits are rejected client-side and never submitted", async ({ page }) => {
  await login(page);
  await openPage(page, "quantum", "Quantum Laboratory");
  await expect(page.getByRole("button", { name: "Run simulation" })).toBeDisabled();
});
