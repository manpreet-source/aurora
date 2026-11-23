import { ApiError, isAbortError, networkError } from "./errors";
import type { ApiClient, RequestOptions } from "./client";

export interface RawSseEvent {
  id: string | null;
  event: string;
  data: string;
  retry: number | null;
}

/**
 * Incremental parser for the text/event-stream wire format (CONTRACT section 7).
 * Handles CRLF/LF/CR, multi-line data, comments (": ping") and chunk boundaries anywhere.
 */
export class SseParser {
  private buf = "";
  private id: string | null = null;
  private event = "";
  private data: string[] = [];
  private retry: number | null = null;

  feed(chunk: string): RawSseEvent[] {
    let work = this.buf + chunk;
    let hold = "";
    // a trailing "\r" may be half of "\r\n": keep it until the next chunk decides
    if (work.endsWith("\r")) {
      hold = "\r";
      work = work.slice(0, -1);
    }
    const lines = work.split(/\r\n|\n|\r/);
    this.buf = (lines.pop() ?? "") + hold;
    const out: RawSseEvent[] = [];
    for (const l of lines) {
      const ev = this.line(l);
      if (ev) out.push(ev);
    }
    return out;
  }

  private line(line: string): RawSseEvent | null {
    if (line === "") {
      if (this.data.length === 0 && !this.event) return null;
      const ev: RawSseEvent = { id: this.id, event: this.event || "message", data: this.data.join("\n"), retry: this.retry };
      this.event = "";
      this.data = [];
      this.retry = null;
      return ev;
    }
    if (line.startsWith(":")) return null;
    const c = line.indexOf(":");
    const field = c === -1 ? line : line.slice(0, c);
    let value = c === -1 ? "" : line.slice(c + 1);
    if (value.startsWith(" ")) value = value.slice(1);
    if (field === "event") this.event = value;
    else if (field === "data") this.data.push(value);
    else if (field === "id") this.id = value.includes("\0") ? this.id : value;
    else if (field === "retry" && /^\d+$/.test(value)) this.retry = Number(value);
    return null;
  }
}

/** Yield raw events from a byte stream. Releases the reader when done or aborted. */
export async function* readSse(body: ReadableStream<Uint8Array>, signal?: AbortSignal): AsyncGenerator<RawSseEvent> {
  const reader = body.getReader();
  const decoder = new TextDecoder();
  const parser = new SseParser();
  const onAbort = (): void => void reader.cancel().catch(() => undefined);
  signal?.addEventListener("abort", onAbort, { once: true });
  try {
    for (;;) {
      signal?.throwIfAborted();
      const { value, done } = await reader.read();
      if (done) break;
      for (const ev of parser.feed(decoder.decode(value, { stream: true }))) yield ev;
    }
    for (const ev of parser.feed(decoder.decode())) yield ev;
  } finally {
    signal?.removeEventListener("abort", onAbort);
    reader.releaseLock();
  }
}

export interface TypedSseEvent<E> {
  /** Parsed `{type, data}` event. */
  event: E;
  id: string | null;
}

export interface StreamOptions {
  method?: "GET" | "POST";
  body?: unknown;
  query?: object;
  signal?: AbortSignal;
  headers?: Record<string, string>;
  /** Event types after which the stream is finished (server closes; no reconnect). */
  terminal: ReadonlySet<string>;
  /** Reconnect with Last-Event-ID when the connection drops before a terminal event (task streams only). */
  resume?: { maxRetries: number; baseDelayMs?: number; lastEventId?: string | null };
  /** Called on reconnect attempts so the UI can show it. */
  onReconnect?: (attempt: number, error: ApiError) => void;
  /** Injectable delay for tests. */
  sleep?: (ms: number, signal?: AbortSignal) => Promise<void>;
}

function abortableSleep(ms: number, signal?: AbortSignal): Promise<void> {
  return new Promise((resolve, reject) => {
    if (signal?.aborted) return reject(signal.reason ?? new DOMException("Aborted", "AbortError"));
    const t = setTimeout(resolve, ms);
    signal?.addEventListener(
      "abort",
      () => {
        clearTimeout(t);
        reject(signal.reason ?? new DOMException("Aborted", "AbortError"));
      },
      { once: true },
    );
  });
}

function parseData(raw: RawSseEvent): unknown {
  try {
    return raw.data === "" ? {} : JSON.parse(raw.data);
  } catch (e) {
    throw new ApiError({
      status: 200,
      code: "invalid_response",
      message: `Malformed "${raw.event}" event from the server.`,
      cause: e,
    });
  }
}

/**
 * POST/GET an SSE endpoint through the API client (cookies, CSRF, 401 refresh) and yield typed events.
 * Ends after a terminal event. If the connection ends without one: resumable streams reconnect with
 * Last-Event-ID (bounded retries); others throw ApiError("stream_interrupted"). Aborting rejects with AbortError.
 */
export async function* streamEvents<E extends { type: string }>(
  client: ApiClient,
  path: string,
  opts: StreamOptions,
): AsyncGenerator<TypedSseEvent<E>> {
  const sleep = opts.sleep ?? abortableSleep;
  let lastId = opts.resume?.lastEventId ?? null;
  let retries = 0;
  for (;;) {
    const req: RequestOptions = {
      query: opts.query,
      body: opts.body,
      signal: opts.signal,
      accept: "text/event-stream",
      headers: { ...opts.headers, ...(lastId ? { "Last-Event-ID": lastId } : {}) },
    };
    let failure: ApiError | null = null;
    try {
      const res = await client.fetchRaw(opts.method ?? "GET", path, req);
      if (!res.body) throw new ApiError({ status: res.status, code: "invalid_response", message: "Empty stream body." });
      for await (const raw of readSse(res.body, opts.signal)) {
        if (raw.id) lastId = raw.id;
        retries = 0;
        yield { event: { type: raw.event, data: parseData(raw) } as unknown as E, id: raw.id };
        if (opts.terminal.has(raw.event)) return;
      }
      failure = new ApiError({
        status: 0,
        code: "stream_interrupted",
        message: "The stream ended before completion.",
      });
    } catch (e) {
      if (isAbortError(e) || opts.signal?.aborted) throw e;
      failure = e instanceof ApiError ? e : networkError(e);
      // only transport-level failures are worth resuming; HTTP errors (4xx/5xx) are final
      if (failure.status !== 0) throw failure;
    }
    if (!opts.resume || retries >= opts.resume.maxRetries) throw failure;
    retries += 1;
    opts.onReconnect?.(retries, failure);
    await sleep(Math.min((opts.resume.baseDelayMs ?? 500) * 2 ** (retries - 1), 8000), opts.signal);
  }
}
