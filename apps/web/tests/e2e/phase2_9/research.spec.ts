import { expect, test } from "@playwright/test";
import { login, openPage, uid, watch } from "./helpers";

// Independent of the parent config (60 s default): real flows through the task engine can take longer.
test.describe.configure({ timeout: 90_000 });

test.describe("/research", () => {
  test("create a project, add a paper and a hypothesis, search literature honestly, build a report", async ({ page }) => {
    await login(page);
    const issues = watch(page);
    await openPage(page, "research", "Research Laboratory");
    const title = `E2E project ${uid()}`;

    await page.getByRole("button", { name: "New project" }).first().click();
    const dlg = page.getByRole("dialog");
    await dlg.getByLabel("Title").fill(title);
    await dlg.getByLabel("Objective").fill("Check how a project, a paper and a hypothesis are stored.");
    await dlg.getByRole("button", { name: "Create project" }).click();
    await expect(page.getByRole("heading", { level: 2, name: title })).toBeVisible();

    const sections = page.getByRole("tablist", { name: "Project sections" });

    // Paper added by hand: stored as a manual entry (no source claimed).
    await sections.getByRole("tab", { name: /^Papers/ }).click();
    await page.getByRole("button", { name: "Add paper manually" }).click();
    const paperTitle = `Manual paper ${uid()}`;
    await page.getByRole("dialog").getByLabel("Title").fill(paperTitle);
    await page.getByRole("dialog").getByRole("button", { name: "Add paper" }).click();
    await expect(page.getByText(paperTitle)).toBeVisible();
    await expect(sections.getByRole("tab", { name: "Papers (1)" })).toBeVisible();

    // Hypothesis: starts with a server-assigned status; never silently "verified".
    await sections.getByRole("tab", { name: /^Hypotheses/ }).click();
    await page.getByRole("button", { name: "Add hypothesis" }).first().click();
    await page.getByRole("dialog").getByLabel("Statement").fill("Stored hypotheses keep an explicit verification status.");
    await page.getByRole("dialog").getByRole("button", { name: "Add hypothesis" }).click();
    await expect(page.getByText("Stored hypotheses keep an explicit verification status.")).toBeVisible();
    await expect(sections.getByRole("tab", { name: "Hypotheses (1)" })).toBeVisible();

    // Literature search reaches live scholarly APIs when the host has network access, so e2e never lets it out:
    // the route is answered locally with the backend's documented 503 "unavailable" envelope. This checks the page
    // reports unavailability instead of inventing papers. (The live adapters are covered by backend stub tests.)
    let egressAttempts = 0;
    await page.route("**/api/v1/research/projects/*/papers/search-preview", async (route) => {
      egressAttempts += 1;
      await route.fulfill({
        status: 503,
        contentType: "application/json",
        body: JSON.stringify({ error: { code: "unavailable", message: "All selected sources are unavailable (offline stub).", details: null, request_id: "e2e-stub" } }),
      });
    });
    await sections.getByRole("tab", { name: "Literature search" }).click();
    await page.getByLabel("Query").fill("quantum error correction");
    await page.getByRole("button", { name: "Search", exact: true }).click();
    await expect(page.getByText(/unavailable/i).first()).toBeVisible({ timeout: 30_000 });
    expect(egressAttempts).toBe(1);
    await expect(page.getByRole("button", { name: /Import/ })).toHaveCount(0);

    // Report is built only from stored records.
    await sections.getByRole("tab", { name: "Reports" }).click();
    await page.getByRole("button", { name: "Generate report" }).click();
    await expect(page.getByText(paperTitle).first()).toBeVisible({ timeout: 30_000 });

    // Only the deliberately stubbed 503 above is allowed.
    const unexpected = issues.filter((m) => !/search-preview|status of 503/.test(m));
    expect(unexpected, unexpected.join("\n")).toEqual([]);
  });
});
