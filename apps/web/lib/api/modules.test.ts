import { describe, expect, it, vi } from "vitest";
import { ApiClient } from "./client";
import { createApi } from "./endpoints";
import { createModuleApi } from "./endpoints-modules";
import { filenameFromDisposition } from "./download";
import { ROUTE_CASES } from "./endpoints-modules.cases";

const json = (body: unknown, init: ResponseInit = {}) =>
  new Response(JSON.stringify(body), { headers: { "Content-Type": "application/json" }, ...init });

function mk(impl: (url: string, init: RequestInit) => Response = () => json({})) {
  const fn = vi.fn(async (u: RequestInfo | URL, i?: RequestInit) => impl(String(u), i ?? {}));
  const client = new ApiClient({ baseUrl: "/api/v1", fetch: fn as unknown as typeof fetch, getCsrfToken: () => "csrf", onUnauthorized: vi.fn() });
  return { fn, api: createApi(client), mods: createModuleApi(client) };
}


describe("module api", () => {
  it("exposes all 38 groups and merges them into createApi without clobbering Phase 1 groups", () => {
    const { api, mods } = mk();
    expect(Object.keys(mods)).toHaveLength(38);
    for (const g of Object.keys(mods)) expect(api).toHaveProperty(g);
    expect(typeof api.security.decide).toBe("function");
    expect(typeof api.tasks.stream).toBe("function");
    expect(typeof api.agentRegistry.list).toBe("function");
  });

  it("route table has no duplicate function names per group", () => {
    const seen = new Set<string>();
    for (const [g, fn] of ROUTE_CASES) {
      expect(seen.has(`${g}.${fn}`), `${g}.${fn}`).toBe(false);
      seen.add(`${g}.${fn}`);
    }
    expect(ROUTE_CASES.length).toBe(328);
  });

  it.each(ROUTE_CASES.map((c) => [`${c[0]}.${c[1]} ${c[2]} ${c[3]}`, c] as const))("%s hits the documented route", async (_n, c) => {
    const [g, fn, method, path, params, hasBody, idem] = c;
    const { fn: fetchMock, mods } = mk();
    const group = (mods as unknown as Record<string, Record<string, (...a: unknown[]) => Promise<unknown>>>)[g]!;
    const pvals = params.map((_, i) => `id${i + 1}`);
    const args: unknown[] = [...pvals];
    if (hasBody) args.push({ probe: 1 });
    await group[fn]!(...args);
    const [url, init] = fetchMock.mock.calls[0]!;
    let expected = path;
    params.forEach((p, i) => (expected = expected.replace(`{${p}}`, pvals[i]!)));
    expect(String(url)).toBe(`/api/v1${expected}`);
    expect(init!.method).toBe(method);
    expect(init!.credentials).toBe("include");
    const h = init!.headers as Record<string, string>;
    if (method === "GET") expect(h["X-CSRF-Token"]).toBeUndefined();
    else expect(h["X-CSRF-Token"]).toBe("csrf");
    if (hasBody) expect(init!.body).toBe('{"probe":1}');
    else expect(init!.body).toBeUndefined();
    if (idem) expect(h["Idempotency-Key"]).toBeTruthy();
    else expect(h["Idempotency-Key"]).toBeUndefined();
  });

  it("passes query params and honours a caller idempotency key", async () => {
    const { fn, mods } = mk(() => json({ items: [], next_cursor: null }));
    await mods.agentRegistry.list({ limit: 5, status: "active", q: "" });
    expect(String(fn.mock.calls[0]![0])).toBe("/api/v1/agents?limit=5&status=active");
    await mods.agentRegistry.create({ key: "k", name: "n" }, "idem-1");
    expect((fn.mock.calls[1]![1]!.headers as Record<string, string>)["Idempotency-Key"]).toBe("idem-1");
  });

  it("surfaces 409 approval_required as ApiError with the approval id", async () => {
    const { mods } = mk(() => json({ error: { code: "approval_required", message: "x", details: { approval_id: "ap1" } } }, { status: 409 }));
    await expect(mods.tools.execute("shell", { arguments: {} } as never)).rejects.toMatchObject({ code: "approval_required", approvalId: "ap1" });
  });

  it("downloads return a blob and the server filename", async () => {
    const { mods } = mk(
      () => new Response("a,b", { headers: { "Content-Disposition": 'attachment; filename="run-1.csv"', "Content-Type": "text/csv" } }),
    );
    const d = await mods.simCore.downloadRunsExport("r1", { format: "csv" });
    expect(d.filename).toBe("run-1.csv");
    expect(d.contentType).toBe("text/csv");
    expect(await d.blob.text()).toBe("a,b");
  });

  it("parses Content-Disposition safely", () => {
    expect(filenameFromDisposition("attachment; filename*=UTF-8''a%20b.json", "x")).toBe("a b.json");
    expect(filenameFromDisposition(null, "fallback")).toBe("fallback");
    expect(filenameFromDisposition("attachment; filename=\"%E0%A4%A\"", "f")).toBe("%E0%A4%A");
  });
});
