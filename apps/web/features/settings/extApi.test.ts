import { afterEach, describe, expect, it, vi } from "vitest";
import { extApi } from "./extApi";

type Call = { url: string; method: string; body: unknown };
function stub(status = 200, body: unknown = {}) {
  const calls: Call[] = [];
  vi.stubGlobal("fetch", vi.fn(async (u: RequestInfo | URL, i?: RequestInit) => {
    calls.push({ url: String(u), method: i?.method ?? "GET", body: i?.body ? JSON.parse(String(i.body)) : undefined });
    return status === 204 ? new Response(null, { status }) : new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
  }));
  return calls;
}
afterEach(() => vi.unstubAllGlobals());

describe("extApi wiring", () => {
  it("MFA verify posts the code and returns one-time recovery codes", async () => {
    const calls = stub(200, { enabled: true, recovery_codes: ["a", "b"] });
    const r = await extApi.mfaVerify("123456");
    expect(calls[0]).toMatchObject({ url: "/api/v1/auth/mfa/verify", method: "POST", body: { code: "123456" } });
    expect(r.recovery_codes).toHaveLength(2);
  });
  it("MFA disable sends password and code", async () => {
    const calls = stub(204);
    await extApi.mfaDisable("pw", "654321");
    expect(calls[0]).toMatchObject({ url: "/api/v1/auth/mfa/disable", body: { password: "pw", code: "654321" } });
  });
  it("encodes ids in session and lockout paths", async () => {
    const calls = stub(204);
    await extApi.revokeSession("a/b");
    await extApi.clearLockout("x y");
    expect(calls[0]).toMatchObject({ url: "/api/v1/auth/sessions/a%2Fb", method: "DELETE" });
    expect(calls[1]).toMatchObject({ url: "/api/v1/auth/lockouts/x%20y/clear", method: "POST" });
  });
  it("in-place restore carries the bound approval id", async () => {
    const calls = stub(200, { ok: true });
    await extApi.restoreBackup("b1", { target: "in_place", approval_id: "ap1" });
    expect(calls[0]).toMatchObject({ url: "/api/v1/backups/b1/restore", body: { target: "in_place", approval_id: "ap1" } });
  });
  it("saves preferences with PUT and retention with PUT", async () => {
    const calls = stub(200, {});
    await extApi.savePrefs({ channels: { system: { in_app: false, webhook: true } }, min_severity: "warning" });
    await extApi.saveRetention({ keep_last: 5, keep_days: null });
    expect(calls.map((c) => [c.method, c.url])).toEqual([["PUT", "/api/v1/notifications/preferences"], ["PUT", "/api/v1/backups/retention"]]);
  });
  it("surfaces server errors instead of swallowing them", async () => {
    stub(403, { error: { code: "forbidden", message: "no", request_id: "r1" } });
    await expect(extApi.webhooks()).rejects.toBeTruthy();
  });
});
