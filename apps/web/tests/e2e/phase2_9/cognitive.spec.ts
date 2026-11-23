import { expect, test } from "@playwright/test";
import { login, openPage, uid, watch } from "./helpers";

// Independent of the parent config (60 s default): real flows through the task engine can take longer.
test.describe.configure({ timeout: 90_000 });

test.describe("/cognitive", () => {
  test("makes no consciousness claim and shows only computed/stored measurements", async ({ page }) => {
    await login(page);
    const issues = watch(page);
    await openPage(page, "cognitive", "Cognitive research");
    await expect(page.getByText(/do not indicate consciousness, sentience, self-awareness, or understanding/i)).toBeVisible();
    // Empty tenant: calibration/self-assessment say there is no graded evidence instead of inventing numbers.
    await expect(page.getByText("No graded evidence yet").first()).toBeVisible();
    await page.waitForLoadState("networkidle");
    expect(issues, issues.join("\n")).toEqual([]);
  });

  test("uncertainty estimate is a labelled heuristic, not a probability of being correct", async ({ page }) => {
    await login(page);
    const issues = watch(page);
    await openPage(page, "cognitive", "Cognitive research");
    await page.getByRole("tab", { name: "Uncertainty" }).click();
    await page.getByLabel("Question (optional)").fill("What is the boiling point of water at sea level?");
    await page.getByLabel("Answer to assess").fill("It is probably around 100 degrees Celsius, but I am not certain.");
    await page.getByLabel("Other sampled answers").fill("100 C\n99.9 C\nabout 100 C");
    await page.getByRole("button", { name: "Estimate uncertainty" }).click();
    await expect(page.getByText("heuristic, not calibrated")).toBeVisible({ timeout: 30_000 });
    await expect(page.getByRole("meter", { name: "Uncertainty" })).toBeVisible();
    await expect(page.getByText(/^Method:/)).toBeVisible();
    await page.waitForLoadState("networkidle");
    expect(issues, issues.join("\n")).toEqual([]);
  });

  test("knowledge-limit check reports retrieval coverage honestly", async ({ page }) => {
    await login(page);
    const issues = watch(page);
    await openPage(page, "cognitive", "Cognitive research");
    await page.getByRole("tab", { name: "Knowledge limits" }).click();
    await page.getByLabel("Question to check").fill("What does the stored memory say about quantum error correction?");
    await page.getByRole("button", { name: "Check coverage" }).click();
    await expect(page.getByText("Memory hits", { exact: true })).toBeVisible({ timeout: 30_000 });
    await expect(page.getByText("Document hits", { exact: true })).toBeVisible();
    // Empty tenant: nothing is covered; the verdict must not claim coverage.
    await expect(page.getByText(/not covered|unknown|partial/i).first()).toBeVisible();
    await page.waitForLoadState("networkidle");
    expect(issues, issues.join("\n")).toEqual([]);
  });

  test("BCI registry entry is stored as research metadata", async ({ page }) => {
    await login(page);
    const issues = watch(page);
    await openPage(page, "cognitive", "Cognitive research");
    await page.getByRole("tab", { name: "BCI registry" }).click();
    const title = `E2E BCI note ${uid()}`;
    await page.getByLabel("Title", { exact: true }).fill(title);
    await page.getByLabel("Summary", { exact: true }).fill("Literature-level registry entry; no device is connected and no neural data is handled.");
    await page.getByRole("button", { name: "Add entry" }).click();
    await expect(page.getByText(title)).toBeVisible();
    await page.waitForLoadState("networkidle");
    expect(issues, issues.join("\n")).toEqual([]);
  });
});
