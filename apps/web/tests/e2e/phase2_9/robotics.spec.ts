import { expect, test } from "@playwright/test";
import { apiCall, createUserWithRoles, login, loginAs, openPage, uid, watch } from "./helpers";

// Independent of the parent config (60 s default): real flows through the task engine can take longer.
test.describe.configure({ timeout: 90_000 });

test.describe("/robotics", () => {
  test("adapters: real adapters report unavailable, only the simulated arm is usable", async ({ page }) => {
    await login(page);
    const issues = watch(page);
    await openPage(page, "robotics", "Robotics");
    await expect(page.getByText(/No physical robot is connected/i)).toBeVisible();
    await page.getByRole("tab", { name: "Adapters" }).click();
    const panel = page.getByRole("tabpanel");
    await expect(panel.getByText("ros2").first()).toBeVisible();
    await expect(panel.getByText(/unavailable/i).first()).toBeVisible();
    await expect(panel.getByText(/simulat/i).first()).toBeVisible();
    await page.waitForLoadState("networkidle");
    expect(issues, issues.join("\n")).toEqual([]);
  });

  test("simulated device: command needs a human approval from someone else, then runs in simulation only", async ({ page, browser }) => {
    await login(page);
    const issues = watch(page);
    await openPage(page, "robotics", "Robotics");

    const name = `e2e-arm-${uid()}`;
    await page.getByLabel("Name", { exact: true }).fill(name);
    await page.getByRole("combobox", { name: /^Adapter/ }).selectOption("simulated_arm");
    await page.getByRole("button", { name: "Register device" }).click();
    await expect(page.getByText("Simulation only.")).toBeVisible();

    await page.getByRole("combobox", { name: /^Action/ }).selectOption("move_joint");
    // Invalid parameters are rejected by the adapter's limits check and logged with the reason (no approval is asked for).
    // NOTE: the page's own example hint says {"angle": 0.4}, but the simulated arm requires "angle_deg" (reported to the UI owner).
    await page.getByLabel("Parameters (JSON object)").fill('{"joint": 1, "angle": 0.2}');
    await page.getByRole("button", { name: "Request command" }).click();
    await expect(page.getByText("unexpected params for move_joint")).toBeVisible({ timeout: 30_000 });

    await page.getByLabel("Parameters (JSON object)").fill('{"joint": 1, "angle_deg": 20}');
    await page.getByRole("button", { name: "Request command" }).click();
    const notice = page.getByRole("status").filter({ hasText: "Approval id" });
    await expect(notice).toBeVisible({ timeout: 30_000 });
    const approvalId = (await notice.locator("span.font-mono").first().innerText()).trim();
    expect(approvalId).toMatch(/^[0-9a-f-]{36}$/);

    // Self-approval is refused by the server (high risk).
    const self = await apiCall(page, "POST", `/security/approvals/${approvalId}/decide`, { decision: "approve" });
    expect(self.status).toBeGreaterThanOrEqual(400);
    expect(self.status).toBeLessThan(500);

    // A different human (explicit-permission admin) approves; the command log shows it still pending until run.
    const approver = await createUserWithRoles(page, ["admin"]);
    const other = await browser.newContext({ baseURL: page.url().split("/robotics")[0] });
    const op = await other.newPage();
    await loginAs(op, approver);
    const dec = await apiCall(op, "POST", `/security/approvals/${approvalId}/decide`, { decision: "approve", note: "e2e approval" });
    expect(dec.status, JSON.stringify(dec.body)).toBeLessThan(300);
    await other.close();

    const run = page.getByRole("button", { name: /Run approved command move_joint/ });
    await expect(run).toBeVisible();
    await run.click();
    // Honesty: the outcome is labelled "in simulation"; the simulated arm's state really changed (joint 1 -> 20 deg).
    await expect(page.getByText("Executed in simulation", { exact: true })).toBeVisible({ timeout: 30_000 });
    await expect(page.getByText("Executed in simulation. No physical robot moved.")).toBeVisible();
    await expect(page.locator("pre").filter({ hasText: '"joints_deg"' }).first()).toContainText("20");
    await page.waitForLoadState("networkidle");
    const unexpected = issues.filter((m) => !/status of (403|409|428)/.test(m));
    expect(unexpected, unexpected.join("\n")).toEqual([]);
  });

  test("registering a real (hardware) adapter is refused as unavailable", async ({ page }) => {
    await login(page);
    await openPage(page, "robotics", "Robotics");
    await page.getByLabel("Name", { exact: true }).fill(`e2e-ros-${uid()}`);
    await page.getByRole("combobox", { name: /^Adapter/ }).selectOption("ros2");
    await page.getByRole("button", { name: "Register device" }).click();
    await expect(page.getByText(/unavailable/i).first()).toBeVisible();
    await expect(page.getByText("Simulation only.")).toHaveCount(0);
  });
});
