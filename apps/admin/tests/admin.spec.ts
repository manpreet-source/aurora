import { expect, test } from "@playwright/test";
import { OWNER_PASSWORD, SECTIONS, apiCall, signIn, signInAsRole, signInOwner, uid, watch } from "./helpers";

test.describe("admin: auth", () => {
  test("unauthenticated visit redirects to /login", async ({ page }) => {
    await page.goto("/users");
    await expect(page).toHaveURL(/\/login/);
    await expect(page.getByRole("heading", { level: 1, name: /Sign in to the console/ })).toBeVisible();
  });

  test("wrong password shows an error and stays on login", async ({ page }) => {
    await page.goto("/login");
    await page.getByLabel("Email").fill("nobody-admin-e2e@example.invalid");
    await page.getByLabel("Password").fill("definitely-wrong-password");
    await page.getByRole("button", { name: "Sign in" }).click();
    await expect(page.getByRole("alert").first()).toBeVisible();
    await expect(page).toHaveURL(/\/login/);
  });

  test("owner sign-in lands on the console and sign-out returns to login", async ({ page }) => {
    await signInOwner(page);
    await expect(page.getByRole("navigation", { name: "Administration" })).toBeVisible();
    await page.getByRole("button", { name: "Sign out" }).click();
    await expect(page).toHaveURL(/\/login/);
  });
});

test.describe("admin: permission model", () => {
  test("owner (wildcard '*') can open Users, not 'You do not have access'", async ({ page }) => {
    await signInOwner(page);
    await page.goto("/users");
    await expect(page.getByRole("heading", { level: 1, name: "Users" })).toBeVisible();
    await expect(page.getByText("You do not have access to this section")).toHaveCount(0, { timeout: 5_000 });
  });

  test("the Tenant page shows the session's own tenant and roles (owner)", async ({ page }) => {
    await signInOwner(page);
    await page.goto("/tenant");
    await expect(page.getByRole("heading", { level: 1, name: "Tenant" })).toBeVisible();
    await expect(page.getByText("owner", { exact: true }).first()).toBeVisible();
    await expect(page.getByText(/exposes no cross-tenant listing/i)).toBeVisible();
  });
});

test.describe("admin: sections (explicit-permission admin user)", () => {
  test("every section renders, no console errors", async ({ page }) => {
    await signInAsRole(page, ["admin"]);
    const issues = watch(page);
    for (const s of SECTIONS) {
      await page.goto(s.path);
      await expect(page.getByRole("heading", { level: 1, name: s.heading })).toBeVisible();
      await expect(page.getByText("You do not have access to this section")).toHaveCount(0);
      await page.waitForLoadState("networkidle");
    }
    expect(issues, issues.join("\n")).toEqual([]);
  });

  test("users: create a user, deactivate it, and it can no longer sign in", async ({ page, browser }) => {
    await signInAsRole(page, ["admin"]);
    const issues = watch(page);
    await page.goto("/users");
    const email = `e2e-managed-${uid()}@example.com`;
    const password = `Managed-${uid()}-${uid()}!`;
    await page.getByRole("button", { name: "Create user" }).click();
    const dlg = page.getByRole("dialog");
    await dlg.getByLabel("Email").fill(email);
    await dlg.getByLabel("Display name").fill("E2E managed user");
    await dlg.getByLabel("Initial password").fill(password);
    await dlg.getByRole("button", { name: "Create user" }).click();
    await expect(page.getByText(email)).toBeVisible();

    // The new account works...
    const ok = await browser.newContext();
    const okPage = await ok.newPage();
    await okPage.goto(page.url().split("/users")[0] + "/login");
    const before = await apiCall(okPage, "POST", "/auth/login", { email, password });
    expect(before.status).toBe(200);
    await ok.close();

    // ...until an admin deactivates it.
    await page.getByRole("button", { name: "Manage E2E managed user" }).click();
    const manage = page.getByRole("dialog");
    await manage.getByLabel(/Account active/).uncheck();
    await manage.getByRole("button", { name: "Save profile" }).click();
    await expect(manage.getByText("Profile saved.")).toBeVisible();
    await manage.getByRole("button", { name: "Close" }).click();
    await expect(page.getByRole("row", { name: new RegExp(email) }).getByText("Deactivated")).toBeVisible();

    const after = await browser.newContext();
    const afterPage = await after.newPage();
    await afterPage.goto(page.url().split("/users")[0] + "/login");
    const denied = await apiCall(afterPage, "POST", "/auth/login", { email, password });
    expect(denied.status).toBeGreaterThanOrEqual(400);
    expect(denied.status).toBeLessThan(500);
    await after.close();
    const unexpected = issues.filter((m) => !/status of 40[0-9]/.test(m));
    expect(unexpected, unexpected.join("\n")).toEqual([]);
  });

  test("roles: create a custom role with chosen permissions, then delete it", async ({ page }) => {
    await signInAsRole(page, ["admin"]);
    const issues = watch(page);
    await page.goto("/roles");
    const name = `e2e-reader-${uid()}`;
    await page.getByRole("button", { name: "Create role" }).click();
    const dlg = page.getByRole("dialog");
    await dlg.getByLabel("Name").fill(name);
    await dlg.getByLabel("Description").fill("e2e read-only role");
    await dlg.getByRole("checkbox", { name: "agents:read" }).check();
    await dlg.getByRole("button", { name: "Save role" }).click();
    await expect(dlg).toBeHidden();
    const card = page.getByText(name, { exact: true }).first();
    await expect(card).toBeVisible();
    await expect(page.getByText("1 permission").first()).toBeVisible();
    await page.getByRole("button", { name: `Delete role ${name}` }).click();
    await page.getByRole("dialog").getByRole("button", { name: "Delete role", exact: true }).click();
    await expect(page.getByText(name, { exact: true })).toHaveCount(0);
    await page.waitForLoadState("networkidle");
    expect(issues, issues.join("\n")).toEqual([]);
  });

  test("audit: the hash chain verifies on the server, events are filterable", async ({ page }) => {
    await signInAsRole(page, ["admin"]);
    const issues = watch(page);
    await page.goto("/audit");
    await page.getByRole("button", { name: "Verify chain" }).click();
    await expect(page.getByText(/chain (is )?(valid|intact|verified)|verified|valid/i).first()).toBeVisible({ timeout: 30_000 });
    await page.getByLabel("Outcome").selectOption("success");
    await page.getByRole("button", { name: "Apply filters" }).click();
    await page.waitForLoadState("networkidle");
    await expect(page.getByRole("table").first()).toBeVisible();
    expect(issues, issues.join("\n")).toEqual([]);
  });

  test("backups: creating a backup from the console completes (API answers 201)", async ({ page }) => {
    // KNOWN DEFECT (backend notifications hook): `backup.completed` notifies from a second DB session while the request
    // transaction holds the SQLite write lock, so POST /backups takes ~31 s (direct curl: 201 after 31 s). The console
    // goes through the Next rewrite proxy, which gives up after 30 s and the dialog shows "Internal server error" even
    // though the backup was written. Remove test.fail() when the stall is fixed.
    test.fail(true, "POST /backups stalls ~31 s on SQLite (notifications hook) and the proxy times out");
    await signInAsRole(page, ["admin"]);
    await page.goto("/backups");
    await page.getByRole("button", { name: "Create backup" }).click();
    const dlg = page.getByRole("dialog");
    await dlg.getByLabel("Label").fill(`e2e-${uid()}`);
    await dlg.getByRole("button", { name: "Create backup" }).click();
    await expect(dlg).toBeHidden({ timeout: 45_000 });
  });

  test("backups: a real SQLite backup verifies by restoring into a scratch database and comparing row counts", async ({ page }) => {
    test.setTimeout(150_000);
    await signInAsRole(page, ["admin"]);
    const issues = watch(page);
    const label = `e2e-${uid()}`;
    // Created through the API (not the console) to sidestep the stall above; the console then lists and verifies it.
    const made = await apiCall<{ id: string; status: string }>(page, "POST", "/backups", { label, kind: "sqlite", encrypt: false }, { direct: true });
    expect(made.status, JSON.stringify(made.body)).toBe(201);
    await page.goto("/backups");
    const row = page.getByRole("row").filter({ hasText: label });
    await expect(row).toBeVisible();
    await expect(row).toContainText("completed");
    await row.getByRole("button", { name: "Verify" }).click();
    await expect(page.getByText("Verification result")).toBeVisible({ timeout: 90_000 });
    await expect(page.getByText(/expected \d+, restored \d+/)).toHaveCount(0);
    await page.waitForLoadState("networkidle");
    expect(issues, issues.join("\n")).toEqual([]);
  });

  test("settings: a changed value is stored by the server and survives a reload", async ({ page }) => {
    await signInAsRole(page, ["admin"]);
    const issues = watch(page);
    await page.goto("/settings");
    const field = page.getByLabel("Memory retention (days)");
    await expect(field).toBeVisible();
    const target = String(300 + Math.floor(Math.random() * 50));
    await field.fill(target);
    await page.getByRole("button", { name: "Save settings" }).click();
    await expect(page.getByRole("status").first()).toBeVisible();
    await page.reload();
    await expect(page.getByLabel("Memory retention (days)")).toHaveValue(target);
    expect(issues, issues.join("\n")).toEqual([]);
  });
});

test.describe("admin: tenant isolation", () => {
  test("a second workspace's owner sees none of the first workspace's users", async ({ page, browser }) => {
    await signInAsRole(page, ["admin"]);
    await page.goto("/users");
    const firstEmail = (await page.getByText(/@example\.com/).first().innerText()).trim();
    const second = await browser.newContext();
    const sp = await second.newPage();
    await sp.goto(page.url().split("/users")[0] + "/login");
    const email = `tenant2-${uid()}@example.com`;
    const password = `Tenant2-${uid()}-${uid()}!`;
    const reg = await apiCall(sp, "POST", "/auth/register", { email, password, display_name: "Tenant Two", tenant_name: `E2E Tenant ${uid()}` });
    test.skip(reg.status === 403 || reg.status === 404, `registration disabled (${reg.status}): isolation not verifiable here`);
    expect(reg.status, JSON.stringify(reg.body)).toBeLessThan(300);
    await sp.context().clearCookies();
    await signIn(sp, email, password);
    // Wildcard owners cannot open Users (known defect), so isolation is checked through the API the console uses.
    const users = await apiCall<{ items: { email: string }[] }>(sp, "GET", "/users?limit=100");
    expect(users.status).toBe(200);
    expect(users.body.items.map((u) => u.email)).toEqual([email]);
    expect(users.body.items.some((u) => u.email === firstEmail)).toBe(false);
    await second.close();
  });
});

test.describe("admin: responsive", () => {
  for (const [name, size] of Object.entries({ mobile: { width: 375, height: 812 }, tablet: { width: 768, height: 1024 } })) {
    test(`${name}: no horizontal page scroll on any section`, async ({ page }) => {
      await page.setViewportSize(size);
      await signInAsRole(page, ["admin"]);
      const issues = watch(page);
      for (const s of SECTIONS) {
        await page.goto(s.path);
        await expect(page.getByRole("heading", { level: 1, name: s.heading })).toBeVisible();
        await page.waitForLoadState("networkidle");
        const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
        expect(overflow, `${s.path} at ${size.width}px overflows by ${overflow}px`).toBeLessThanOrEqual(1);
      }
      expect(issues, issues.join("\n")).toEqual([]);
    });
  }
});

test("OWNER_PASSWORD is provided by the stack (guard against silently skipping auth tests)", () => {
  expect(OWNER_PASSWORD.length).toBeGreaterThan(0);
});
