import { CSRF_COOKIE } from "@/lib/auth/guard";
import type {
  ChatEvent,
  ChatStopIn,
  ChatStopOut,
  ChatStreamIn,
  ConversationCreate,
  ConversationOut,
  ConversationUpdate,
  ExportFormat,
  FeedbackIn,
  FeedbackOut,
  MessageOut,
  ModelOut,
  Page,
  SearchHit,
  TaskCreate,
  TaskKindOut,
  TaskOut,
  TaskStreamEvent,
  UploadOut,
} from "@/lib/api/types";
import type { AgentRun, ApprovalOut, InvokeIn, InvokeOut, RosterEntry, SourceHealth, ToolExecution } from "./agent-types";
import { redirectToLogin, refreshViaFetch } from "@/lib/api/session";
import { SseParser } from "./sse";

/**
 * Chat feature API layer. Thin, self-contained fetch wrapper that follows the CONTRACT client rules
 * (credentials, CSRF double-submit, one /auth/refresh retry on 401, error envelope -> ApiError).
 */
const BASE = "/api/v1";

export class ApiError extends Error {
  constructor(
    readonly status: number,
    readonly code: string,
    message: string,
    readonly requestId: string | null,
    readonly details: unknown = null,
  ) {
    super(message);
    this.name = "ApiError";
  }
}

export function errorInfo(e: unknown): { message: string; requestId: string | null; code: string | null } {
  if (e instanceof ApiError) return { message: e.message, requestId: e.requestId, code: e.code };
  return { message: e instanceof Error ? e.message : "Unexpected error", requestId: null, code: null };
}

function csrf(): string | null {
  if (typeof document === "undefined") return null;
  const m = document.cookie.split("; ").find((c) => c.startsWith(`${CSRF_COOKIE}=`));
  return m ? decodeURIComponent(m.slice(CSRF_COOKIE.length + 1)) : null;
}

async function toError(res: Response): Promise<ApiError> {
  let code = "http_error";
  let message = `Request failed (${res.status})`;
  let details: unknown = null;
  let rid = res.headers.get("X-Request-ID");
  try {
    const body = (await res.json()) as { error?: { code?: string; message?: string; details?: unknown; request_id?: string } };
    if (body.error) {
      code = body.error.code ?? code;
      message = body.error.message ?? message;
      details = body.error.details ?? null;
      rid = body.error.request_id ?? rid;
    }
  } catch {
    /* non-JSON error body: keep status-derived message */
  }
  return new ApiError(res.status, code, message, rid, details);
}

async function send(path: string, init: RequestInit, retried = false): Promise<Response> {
  const method = (init.method ?? "GET").toUpperCase();
  const headers = new Headers(init.headers);
  if (method !== "GET" && method !== "HEAD") {
    const t = csrf();
    if (t) headers.set("X-CSRF-Token", t);
  }
  let res: Response;
  try {
    res = await fetch(`${BASE}${path}`, { ...init, headers, credentials: "include" });
  } catch (e) {
    if (e instanceof DOMException && e.name === "AbortError") throw e;
    throw new ApiError(0, "network_error", "Could not reach the Aurora API.", null);
  }
  if (res.status === 401 && !retried && !path.startsWith("/auth/")) {
    if (await refreshViaFetch(csrf())) return send(path, init, true);
    redirectToLogin();
  }
  if (!res.ok) throw await toError(res);
  return res;
}

function qs(params: Record<string, string | number | boolean | null | undefined>): string {
  const u = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) if (v !== undefined && v !== null && v !== "") u.set(k, String(v));
  const s = u.toString();
  return s ? `?${s}` : "";
}

async function json<T>(path: string, init: RequestInit = {}, body?: unknown): Promise<T> {
  const headers = new Headers(init.headers);
  let payload: BodyInit | undefined;
  if (body !== undefined) {
    headers.set("Content-Type", "application/json");
    payload = JSON.stringify(body);
  }
  const res = await send(path, { ...init, headers, body: payload });
  if (res.status === 204) return undefined as T;
  return (await res.json()) as T;
}

/** Iterate an SSE response. Stops at stream end; callers decide terminal handling. */
async function* sseStream<E>(path: string, init: RequestInit, signal?: AbortSignal): AsyncGenerator<E> {
  const headers = new Headers(init.headers);
  headers.set("Accept", "text/event-stream");
  const res = await send(path, { ...init, headers, signal });
  if (!res.body) throw new ApiError(res.status, "no_body", "The server returned an empty stream.", res.headers.get("X-Request-ID"));
  const reader = res.body.pipeThrough(new TextDecoderStream()).getReader();
  const parser = new SseParser();
  try {
    for (;;) {
      const { done, value } = await reader.read();
      if (done) return;
      for (const m of parser.feed(value)) {
        let data: unknown = {};
        try {
          data = JSON.parse(m.data);
        } catch {
          throw new ApiError(502, "bad_stream", "Received a malformed event from the server.", res.headers.get("X-Request-ID"));
        }
        yield { type: m.event, data } as E;
      }
    }
  } finally {
    reader.cancel().catch(() => undefined);
  }
}

export const chatApi = {
  listConversations: (p: { q?: string; archived?: boolean; cursor?: string | null; limit?: number }) =>
    json<Page<ConversationOut>>(`/conversations${qs({ limit: 50, ...p })}`),
  search: (q: string) => json<Page<SearchHit>>(`/conversations/search${qs({ q, limit: 30 })}`),
  getConversation: (id: string) => json<ConversationOut>(`/conversations/${id}`),
  createConversation: (b: ConversationCreate) => json<ConversationOut>("/conversations", { method: "POST" }, b),
  updateConversation: (id: string, b: ConversationUpdate) => json<ConversationOut>(`/conversations/${id}`, { method: "PATCH" }, b),
  deleteConversation: (id: string) => json<void>(`/conversations/${id}`, { method: "DELETE" }),
  async messages(id: string): Promise<MessageOut[]> {
    const all: MessageOut[] = [];
    let cursor: string | null = null;
    for (let i = 0; i < 50; i++) {
      const page: Page<MessageOut> = await json<Page<MessageOut>>(`/conversations/${id}/messages${qs({ limit: 200, cursor })}`);
      all.push(...page.items);
      if (!page.next_cursor) break;
      cursor = page.next_cursor;
    }
    return all;
  },
  stream: (b: ChatStreamIn, signal: AbortSignal) =>
    sseStream<ChatEvent>("/chat/stream", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(b) }, signal),
  retry: (messageId: string, signal: AbortSignal) => sseStream<ChatEvent>(`/chat/messages/${messageId}/retry`, { method: "POST" }, signal),
  stop: (b: ChatStopIn) => json<ChatStopOut>("/chat/stop", { method: "POST" }, b),
  feedback: (messageId: string, b: FeedbackIn) => json<FeedbackOut>(`/chat/messages/${messageId}/feedback`, { method: "POST" }, b),
  async exportConversation(id: string, format: ExportFormat): Promise<{ blob: Blob; filename: string }> {
    const res = await send(`/chat/conversations/${id}/export${qs({ format })}`, {});
    return { blob: await res.blob(), filename: `conversation-${id.slice(0, 8)}.${format === "json" ? "json" : "md"}` };
  },
  models: () => json<ModelOut[]>("/models?enabled=true"),
  async upload(file: File): Promise<UploadOut> {
    const fd = new FormData();
    fd.set("file", file);
    fd.set("purpose", "chat_attachment");
    return (await (await send("/uploads", { method: "POST", body: fd })).json()) as UploadOut;
  },
  getUpload: (id: string) => json<UploadOut>(`/uploads/${id}`),
  deleteUpload: (id: string) => json<void>(`/uploads/${id}`, { method: "DELETE" }),
  roster: () => json<RosterEntry[]>("/agent-roster"),
  invoke: (key: string, b: InvokeIn) => json<InvokeOut>(`/agent-roster/${encodeURIComponent(key)}/invoke`, { method: "POST" }, b),
  getRun: (id: string) => json<AgentRun>(`/agent-runs/${id}`),
  toolExecutions: (runId: string) => json<Page<ToolExecution>>(`/tools/executions${qs({ run_id: runId, limit: 100 })}`),
  researchSources: () => json<SourceHealth[]>("/research/sources"),
  pendingApprovals: () => json<Page<ApprovalOut>>(`/security/approvals${qs({ status: "pending", limit: 20 })}`),
  getApproval: (id: string) => json<ApprovalOut>(`/security/approvals/${id}`),
  decide: (id: string, b: { decision: "approve" | "reject"; note?: string | null }) =>
    json<ApprovalOut>(`/security/approvals/${id}/decide`, { method: "POST" }, b),
  taskKinds: () => json<TaskKindOut[]>("/tasks/kinds"),
  submitTask: (b: TaskCreate) => json<TaskOut>("/tasks", { method: "POST" }, b),
  getTask: (id: string) => json<TaskOut>(`/tasks/${id}`),
  cancelTask: (id: string) => json<TaskOut>(`/tasks/${id}/cancel`, { method: "POST" }),
  taskEvents: (id: string, signal: AbortSignal) => sseStream<TaskStreamEvent>(`/tasks/${id}/events/stream`, {}, signal),
};

export function downloadBlob(blob: Blob, filename: string): void {
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
