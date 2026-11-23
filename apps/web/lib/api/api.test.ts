import { describe, expect, it, vi } from "vitest";
import { ApiClient } from "./client";
import { chatStreamReducer, initialChatStream } from "./chat-stream";
import { ApiError, describeError, errorFromResponse, isAbortError } from "./errors";
import { createApi } from "./endpoints";
import { createPoller } from "./poller";
import { buildQuery, fetchAllPages, mergePage } from "./query";
import { parseSnippet } from "./snippet";
import { SseParser, readSse, streamEvents } from "./sse";

const json = (body: unknown, init: ResponseInit = {}) =>
  new Response(JSON.stringify(body), { headers: { "Content-Type": "application/json" }, ...init });
const sseBody = (chunks: string[]) =>
  new ReadableStream<Uint8Array>({
    start(c) {
      const e = new TextEncoder();
      for (const ch of chunks) c.enqueue(e.encode(ch));
      c.close();
    },
  });
const sseRes = (chunks: string[]) => new Response(sseBody(chunks), { headers: { "Content-Type": "text/event-stream" } });
const mk = (impl: (url: string, init: RequestInit) => Promise<Response> | Response, extra = {}) => {
  const fn = vi.fn(async (u: RequestInfo | URL, i?: RequestInit) => impl(String(u), i ?? {}));
  const client = new ApiClient({ baseUrl: "/api/v1", fetch: fn as unknown as typeof fetch, getCsrfToken: () => "csrf1", onUnauthorized: vi.fn(), ...extra });
  return { fn, client };
};

describe("errors", () => {
  it("maps the envelope", async () => {
    const e = await errorFromResponse(
      json({ error: { code: "validation_error", message: "bad", details: { errors: [{ loc: ["body", "k"], msg: "too big", type: "x" }] }, request_id: "r1" } }, { status: 422 }),
    );
    expect(e).toBeInstanceOf(ApiError);
    expect([e.status, e.code, e.requestId]).toEqual([422, "validation_error", "r1"]);
    expect(e.validationIssues).toHaveLength(1);
    expect(describeError(e)).toContain("k: too big");
    expect(describeError(e)).toContain("r1");
  });
  it("falls back for non-envelope bodies and reads Retry-After / approval id", async () => {
    const e = await errorFromResponse(new Response("<html>", { status: 502, headers: { "X-Request-ID": "h" } }));
    expect([e.code, e.requestId]).toEqual(["upstream_error", "h"]);
    const r = await errorFromResponse(json({ error: { code: "rate_limited", message: "x" } }, { status: 429, headers: { "Retry-After": "30" } }));
    expect(r.retryAfter).toBe(30);
    const a = await errorFromResponse(json({ error: { code: "approval_required", message: "x", details: { approval_id: "ap" } } }, { status: 409 }));
    expect(a.approvalId).toBe("ap");
  });
});

describe("ApiClient", () => {
  it("sends credentials, JSON, CSRF on unsafe methods, idempotency key", async () => {
    const { fn, client } = mk(() => json({ ok: true }));
    await client.post("/x", { a: 1 }, { idempotencyKey: "k" });
    await client.get("/y", { limit: 5, cursor: null });
    const [u1, i1] = fn.mock.calls[0]!;
    expect(u1).toBe("/api/v1/x");
    expect(i1).toMatchObject({ method: "POST", credentials: "include", body: '{"a":1}' });
    const h = i1!.headers as Record<string, string>;
    expect([h["X-CSRF-Token"], h["Idempotency-Key"], h["Content-Type"]]).toEqual(["csrf1", "k", "application/json"]);
    expect(fn.mock.calls[1]![0]).toBe("/api/v1/y?limit=5");
    expect((fn.mock.calls[1]![1]!.headers as Record<string, string>)["X-CSRF-Token"]).toBeUndefined();
  });
  it("returns undefined on 204 and throws ApiError otherwise", async () => {
    const { client } = mk((u) => (u.endsWith("/a") ? new Response(null, { status: 204 }) : json({ error: { code: "not_found", message: "nope" } }, { status: 404 })));
    await expect(client.delete("/a")).resolves.toBeUndefined();
    await expect(client.get("/b")).rejects.toMatchObject({ status: 404, code: "not_found" });
  });
  it("refreshes once on 401 then retries", async () => {
    let n = 0;
    const { fn, client } = mk((u) => {
      if (u.endsWith("/auth/refresh")) return json({});
      return n++ === 0 ? json({ error: { code: "unauthorized", message: "x" } }, { status: 401 }) : json({ v: 1 });
    });
    await expect(client.get("/me")).resolves.toEqual({ v: 1 });
    expect(fn.mock.calls.map((c) => c[0])).toEqual(["/api/v1/me", "/api/v1/auth/refresh", "/api/v1/me"]);
  });
  it("shares one refresh across concurrent 401s and redirects when refresh fails", async () => {
    const onUnauthorized = vi.fn();
    const { fn, client } = mk(
      (u) => (u.endsWith("/auth/refresh") ? json({ error: { code: "unauthorized", message: "x" } }, { status: 401 }) : json({ error: { code: "unauthorized", message: "x" } }, { status: 401 })),
      { onUnauthorized },
    );
    const rs = await Promise.allSettled([client.get("/a"), client.get("/b")]);
    expect(rs.every((r) => r.status === "rejected")).toBe(true);
    expect(fn.mock.calls.filter((c) => String(c[0]).endsWith("/auth/refresh"))).toHaveLength(1);
    expect(onUnauthorized).toHaveBeenCalled();
  });
  it("does not refresh for login 401", async () => {
    const { fn, client } = mk(() => json({ error: { code: "unauthorized", message: "bad creds" } }, { status: 401 }));
    await expect(client.post("/auth/login", {})).rejects.toMatchObject({ code: "unauthorized" });
    expect(fn).toHaveBeenCalledTimes(1);
  });
  it("maps transport failures to network_error and passes aborts through", async () => {
    const { client } = mk(() => {
      throw new TypeError("fetch failed");
    });
    await expect(client.get("/a")).rejects.toMatchObject({ status: 0, code: "network_error" });
    const c2 = mk(() => {
      throw new DOMException("Aborted", "AbortError");
    }).client;
    await expect(c2.get("/a")).rejects.toSatisfy(isAbortError);
  });
});

describe("query helpers", () => {
  it("builds queries", () => {
    expect(buildQuery({ a: 1, b: undefined, c: null, d: "", e: false, f: ["x", "y"] })).toBe("?a=1&e=false&f=x&f=y");
    expect(buildQuery({})).toBe("");
  });
  it("follows cursors and reports truncation", async () => {
    const pages = [{ items: [1, 2], next_cursor: "a" }, { items: [3], next_cursor: null }];
    const f = vi.fn(async (c: string | null) => pages[c ? 1 : 0]!);
    expect(await fetchAllPages(f)).toEqual({ items: [1, 2, 3], truncated: false });
    expect(await fetchAllPages(async () => ({ items: [1], next_cursor: "z" }), { maxPages: 2 })).toEqual({ items: [1, 1], truncated: true });
  });
  it("merges pages without duplicates", () => {
    expect(mergePage([{ id: "a" }, { id: "b" }], [{ id: "b" }, { id: "c" }], (x) => x.id).map((x) => x.id)).toEqual(["a", "b", "c"]);
  });
  it("parses snippets safely", () => {
    expect(parseSnippet("a &lt;b&gt; <mark>hit &amp; run</mark> end")).toEqual([
      { text: "a <b> ", mark: false },
      { text: "hit & run", mark: true },
      { text: " end", mark: false },
    ]);
  });
});

describe("SSE parser", () => {
  it("handles chunk boundaries, CRLF, comments, multi-line data", () => {
    const p = new SseParser();
    const out = [
      ...p.feed(": ping\n\nid: 1\neve"),
      ...p.feed("nt: token\ndata: {\"a\":\r"),
      ...p.feed("\ndata: 1}\r\n\r"),
      ...p.feed("\nevent: done\ndata: {}\n\n"),
    ];
    expect(out).toEqual([
      { id: "1", event: "token", data: '{"a":\n1}', retry: null },
      { id: "1", event: "done", data: "{}", retry: null },
    ]);
  });
  it("readSse stops on abort", async () => {
    const ctrl = new AbortController();
    const stream = new ReadableStream<Uint8Array>({ start(c) { c.enqueue(new TextEncoder().encode("event: a\ndata: 1\n\n")); } });
    const it = readSse(stream, ctrl.signal);
    expect((await it.next()).value).toMatchObject({ event: "a" });
    ctrl.abort();
    await expect(it.next()).rejects.toBeDefined();
  });
});

describe("streamEvents", () => {
  const ev = (t: string, d: unknown, id?: number) => `${id ? `id: ${id}\n` : ""}event: ${t}\ndata: ${JSON.stringify(d)}\n\n`;
  it("streams chat events and stops at the terminal event", async () => {
    const { client } = mk(() => sseRes([ev("meta", { model_name: "m" }), ev("token", { delta: "Hi", index: 0 }), ev("done", { finish_reason: "stop" }), ev("token", { delta: "x", index: 1 })]));
    const types: string[] = [];
    for await (const { event } of createApi(client).chat.stream({ message: "hi" })) types.push(event.type);
    expect(types).toEqual(["meta", "token", "done"]);
  });
  it("throws stream_interrupted for non-resumable streams that end early", async () => {
    const { client } = mk(() => sseRes([ev("token", { delta: "a", index: 0 })]));
    const run = async () => {
      for await (const _ of createApi(client).chat.stream({ message: "hi" })) void _;
    };
    await expect(run()).rejects.toMatchObject({ code: "stream_interrupted" });
  });
  it("resumes task streams with Last-Event-ID and never after `end`", async () => {
    const seen: Array<string | undefined> = [];
    let n = 0;
    const { client } = mk((_u, init) => {
      seen.push((init.headers as Record<string, string>)["Last-Event-ID"]);
      return n++ === 0 ? sseRes([ev("progress", { progress: 0.5 }, 4)]) : sseRes([ev("status", { status: "succeeded" }, 5), ev("end", {}, 6)]);
    });
    const types: string[] = [];
    const sleep = vi.fn(async () => undefined);
    for await (const { event } of streamEvents(client, "/t", { terminal: new Set(["end"]), resume: { maxRetries: 2 }, sleep })) types.push(event.type);
    expect(types).toEqual(["progress", "status", "end"]);
    expect(seen).toEqual([undefined, "4"]);
    expect(n).toBe(2);
  });
  it("does not retry HTTP errors and surfaces abort", async () => {
    const { client } = mk(() => json({ error: { code: "not_found", message: "x" } }, { status: 404 }));
    const it = streamEvents(client, "/t", { terminal: new Set(["end"]), resume: { maxRetries: 3 } });
    await expect(it.next()).rejects.toMatchObject({ code: "not_found" });
    const ctrl = new AbortController();
    ctrl.abort();
    const { client: c2 } = mk(() => sseRes([]));
    await expect(streamEvents(c2, "/t", { terminal: new Set(["end"]), signal: ctrl.signal }).next()).rejects.toBeDefined();
  });
});

describe("chatStreamReducer", () => {
  it("accumulates tokens, ignores duplicates, takes simulated from meta", () => {
    const meta = { conversation_id: "c", user_message_id: "u", assistant_message_id: "a", model_id: null, model_name: "local-fallback", provider_kind: "local_fallback", simulated: true };
    let s = chatStreamReducer(initialChatStream, { kind: "start" });
    s = chatStreamReducer(s, { kind: "event", event: { type: "meta", data: meta } });
    s = chatStreamReducer(s, { kind: "event", event: { type: "token", data: { delta: "He", index: 0 } } });
    s = chatStreamReducer(s, { kind: "event", event: { type: "token", data: { delta: "He", index: 0 } } });
    s = chatStreamReducer(s, { kind: "event", event: { type: "token", data: { delta: "y", index: 1 } } });
    expect(s.text).toBe("Hey");
    expect(s.meta?.simulated).toBe(true);
    s = chatStreamReducer(s, { kind: "event", event: { type: "done", data: { assistant_message_id: "a", finish_reason: "stop" } } });
    expect(s.phase).toBe("done");
  });
  it("records stream errors with request id and retryability", () => {
    const s = chatStreamReducer(initialChatStream, { kind: "fail", error: new ApiError({ status: 0, code: "stream_interrupted", message: "cut", requestId: "r" }) });
    expect(s.error).toMatchObject({ code: "stream_interrupted", retryable: true, requestId: "r" });
    expect(chatStreamReducer(s, { kind: "abort" }).phase).toBe("error");
  });
});

describe("createPoller", () => {
  it("polls, stops on stopWhen, and backs off on errors", async () => {
    vi.useFakeTimers();
    try {
      let n = 0;
      const data: number[] = [];
      const errors: unknown[] = [];
      const p = createPoller<number>({
        intervalMs: 100,
        fetcher: async () => {
          n++;
          if (n === 1) throw new Error("boom");
          return n;
        },
        onData: (d) => data.push(d),
        onError: (e) => errors.push(e),
        stopWhen: (d) => d >= 3,
      });
      p.start();
      await vi.advanceTimersByTimeAsync(0);
      expect(errors).toHaveLength(1);
      await vi.advanceTimersByTimeAsync(199); // backoff doubled to 200ms
      expect(data).toEqual([]);
      await vi.advanceTimersByTimeAsync(1);
      expect(data).toEqual([2]);
      await vi.advanceTimersByTimeAsync(100);
      expect(data).toEqual([2, 3]);
      await vi.advanceTimersByTimeAsync(1000);
      expect(n).toBe(3);
      p.stop();
    } finally {
      vi.useRealTimers();
    }
  });
  it("aborts the in-flight request on stop and skips ticks while hidden", async () => {
    vi.useFakeTimers();
    try {
      let signal: AbortSignal | undefined;
      const p = createPoller<number>({
        intervalMs: 50,
        fetcher: (s) => ((signal = s), new Promise<number>(() => undefined)),
        onData: () => undefined,
        onError: () => undefined,
      });
      p.start();
      await vi.advanceTimersByTimeAsync(0);
      p.stop();
      expect(signal?.aborted).toBe(true);
      let hidden = true;
      const f = vi.fn(async () => 1);
      const q = createPoller<number>({ intervalMs: 50, fetcher: f, isHidden: () => hidden, onData: () => undefined, onError: () => undefined });
      q.start();
      await vi.advanceTimersByTimeAsync(200);
      expect(f).not.toHaveBeenCalled();
      hidden = false;
      await vi.advanceTimersByTimeAsync(50);
      expect(f).toHaveBeenCalled();
      q.stop();
    } finally {
      vi.useRealTimers();
    }
  });
});
