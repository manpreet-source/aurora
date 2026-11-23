/** Typed endpoint functions, one per row of backend/aurora/contracts/routes.py (paths relative to /api/v1). */
import { apiClient, newIdempotencyKey, type ApiClient } from "./client";
import { streamEvents, type TypedSseEvent } from "./sse";
import { createModuleApi } from "./endpoints-modules";
import type * as T from "./types";

type Sig = AbortSignal | undefined;
const enc = encodeURIComponent;

export const CHAT_TERMINAL = new Set(["done", "stopped", "error"]);
export const TASK_TERMINAL = new Set(["end"]);

export function createApi(c: ApiClient = apiClient) {
  const list = <I>(path: string, q?: T.PageParams & object, s?: Sig) => c.get<T.Page<I>>(path, q, s);
  const idem = (key?: string) => ({ idempotencyKey: key ?? newIdempotencyKey() });

  return {
    ...createModuleApi(c),
    auth: {
      register: (b: T.RegisterIn) => c.post<T.SessionOut>("/auth/register", b),
      login: (b: T.LoginIn) => c.post<T.SessionOut>("/auth/login", b),
      refresh: () => c.post<T.SessionOut>("/auth/refresh"),
      logout: () => c.post<void>("/auth/logout"),
      me: (s?: Sig) => c.get<T.MeOut>("/auth/me", undefined, s),
      changePassword: (b: T.PasswordChangeIn) => c.post<void>("/auth/password", b),
    },
    users: {
      list: (q?: T.PageParams & { q?: string }, s?: Sig) => list<T.UserOut>("/users", q, s),
      create: (b: T.UserCreate, key?: string) => c.post<T.UserOut>("/users", b, idem(key)),
      get: (id: string, s?: Sig) => c.get<T.UserOut>(`/users/${enc(id)}`, undefined, s),
      update: (id: string, b: T.UserUpdate) => c.patch<T.UserOut>(`/users/${enc(id)}`, b),
    },
    rbac: {
      permissions: (s?: Sig) => c.get<T.PermissionOut[]>("/rbac/permissions", undefined, s),
      roles: (s?: Sig) => c.get<T.RoleOut[]>("/rbac/roles", undefined, s),
      createRole: (b: T.RoleCreate) => c.post<T.RoleOut>("/rbac/roles", b),
      updateRole: (id: string, b: T.RoleUpdate) => c.patch<T.RoleOut>(`/rbac/roles/${enc(id)}`, b),
      deleteRole: (id: string) => c.delete(`/rbac/roles/${enc(id)}`),
      userRoles: (userId: string, s?: Sig) => c.get<T.UserRolesOut>(`/rbac/users/${enc(userId)}/roles`, undefined, s),
      setUserRoles: (userId: string, b: T.UserRolesIn) => c.put<T.UserRolesOut>(`/rbac/users/${enc(userId)}/roles`, b),
    },
    audit: {
      events: (q?: T.PageParams & T.AuditQuery, s?: Sig) => list<T.AuditEventOut>("/audit/events", q, s),
      verify: (s?: Sig) => c.get<T.AuditVerifyOut>("/audit/verify", undefined, s),
    },
    health: {
      live: (s?: Sig) => c.get<T.LiveOut>("/health/live", undefined, s),
      ready: (s?: Sig) => c.get<T.ReadyOut>("/health/ready", undefined, s),
      modules: (s?: Sig) => c.get<T.ModuleHealthOut[]>("/health/modules", undefined, s),
      /** Prometheus text exposition. */
      metrics: async (s?: Sig) => (await c.fetchRaw("GET", "/metrics", { signal: s, accept: "text/plain" })).text(),
    },
    security: {
      overview: (s?: Sig) => c.get<T.SecurityOverview>("/security/overview", undefined, s),
      policies: (s?: Sig) => c.get<T.PolicyOut[]>("/security/policies", undefined, s),
      createPolicy: (b: T.PolicyCreate) => c.post<T.PolicyOut>("/security/policies", b),
      updatePolicy: (id: string, b: T.PolicyUpdate) => c.patch<T.PolicyOut>(`/security/policies/${enc(id)}`, b),
      evaluate: (b: T.EvaluateIn) => c.post<T.DecisionOut>("/security/evaluate", b),
      approvals: (q?: T.PageParams & { status?: T.ApprovalStatus }, s?: Sig) => list<T.ApprovalOut>("/security/approvals", q, s),
      approval: (id: string, s?: Sig) => c.get<T.ApprovalOut>(`/security/approvals/${enc(id)}`, undefined, s),
      decide: (id: string, b: T.ApprovalDecisionIn) => c.post<T.ApprovalOut>(`/security/approvals/${enc(id)}/decide`, b),
      stopState: (s?: Sig) => c.get<T.StopStateOut>("/security/stop", undefined, s),
      engageStop: (b: T.StopIn) => c.post<T.StopStateOut>("/security/stop", b),
      releaseStop: () => c.post<T.StopStateOut>("/security/stop/release"),
      scan: (b: T.ScanIn) => c.post<T.ScanOut>("/security/scan", b),
      findings: (q?: T.PageParams & { verdict?: T.ScanVerdict }, s?: Sig) => list<T.FindingRecordOut>("/security/findings", q, s),
    },
    budgets: {
      list: (s?: Sig) => c.get<T.BudgetOut[]>("/budgets", undefined, s),
      create: (b: T.BudgetCreate) => c.post<T.BudgetOut>("/budgets", b),
      update: (id: string, b: T.BudgetUpdate) => c.patch<T.BudgetOut>(`/budgets/${enc(id)}`, b),
      delete: (id: string) => c.delete(`/budgets/${enc(id)}`),
      check: (b: T.BudgetCheckIn) => c.post<T.BudgetCheckOut>("/budgets/check", b),
    },
    providers: {
      list: (s?: Sig) => c.get<T.ProviderOut[]>("/providers", undefined, s),
      create: (b: T.ProviderCreate, key?: string) => c.post<T.ProviderOut>("/providers", b, idem(key)),
      get: (id: string, s?: Sig) => c.get<T.ProviderOut>(`/providers/${enc(id)}`, undefined, s),
      update: (id: string, b: T.ProviderUpdate) => c.patch<T.ProviderOut>(`/providers/${enc(id)}`, b),
      delete: (id: string) => c.delete(`/providers/${enc(id)}`),
      test: (id: string) => c.post<T.ProviderTestOut>(`/providers/${enc(id)}/test`),
    },
    models: {
      list: (q?: T.ModelListQuery, s?: Sig) => c.get<T.ModelOut[]>("/models", q, s),
      create: (b: T.ModelCreate) => c.post<T.ModelOut>("/models", b),
      update: (id: string, b: T.ModelUpdate) => c.patch<T.ModelOut>(`/models/${enc(id)}`, b),
      delete: (id: string) => c.delete(`/models/${enc(id)}`),
      discover: () => c.post<T.DiscoveryOut>("/models/discover"),
    },
    routing: {
      policy: (s?: Sig) => c.get<T.RoutingPolicyOut>("/routing/policy", undefined, s),
      updatePolicy: (b: T.RoutingPolicyUpdate) => c.put<T.RoutingPolicyOut>("/routing/policy", b),
      resolve: (b: T.ResolveIn) => c.post<T.RouteDecision>("/routing/resolve", b),
      circuits: (s?: Sig) => c.get<T.CircuitOut[]>("/routing/circuits", undefined, s),
    },
    usage: {
      summary: (q?: T.UsageSummaryQuery, s?: Sig) => c.get<T.UsageSummary>("/usage/summary", q, s),
      timeseries: (days = 7, s?: Sig) => c.get<T.UsagePoint[]>("/usage/timeseries", { days }, s),
    },
    conversations: {
      list: (q?: T.PageParams & T.ConversationListQuery, s?: Sig) => list<T.ConversationOut>("/conversations", q, s),
      create: (b: T.ConversationCreate, key?: string) => c.post<T.ConversationOut>("/conversations", b, idem(key)),
      search: (q: T.PageParams & { q: string }, s?: Sig) => list<T.SearchHit>("/conversations/search", q, s),
      get: (id: string, s?: Sig) => c.get<T.ConversationOut>(`/conversations/${enc(id)}`, undefined, s),
      update: (id: string, b: T.ConversationUpdate) => c.patch<T.ConversationOut>(`/conversations/${enc(id)}`, b),
      delete: (id: string) => c.delete(`/conversations/${enc(id)}`),
      /** Oldest first; cursor pages forward in time. */
      messages: (id: string, q?: T.PageParams, s?: Sig) => list<T.MessageOut>(`/conversations/${enc(id)}/messages`, q, s),
    },
    chat: {
      /** SSE. Terminal events: done | stopped | error. Not resumable. */
      stream: (b: T.ChatStreamIn, signal?: Sig): AsyncGenerator<TypedSseEvent<T.ChatEvent>> =>
        streamEvents<T.ChatEvent>(c, "/chat/stream", { method: "POST", body: b, signal, terminal: CHAT_TERMINAL }),
      retry: (messageId: string, signal?: Sig): AsyncGenerator<TypedSseEvent<T.ChatEvent>> =>
        streamEvents<T.ChatEvent>(c, `/chat/messages/${enc(messageId)}/retry`, {
          method: "POST",
          body: {},
          signal,
          terminal: CHAT_TERMINAL,
        }),
      stop: (b: T.ChatStopIn) => c.post<T.ChatStopOut>("/chat/stop", b),
      feedback: (messageId: string, b: T.FeedbackIn) => c.post<T.FeedbackOut>(`/chat/messages/${enc(messageId)}/feedback`, b),
      /** Returns the file for the browser to save. */
      export: async (id: string, format: T.ExportFormat = "json", s?: Sig) => {
        const res = await c.fetchRaw("GET", `/chat/conversations/${enc(id)}/export`, {
          query: { format },
          signal: s,
          accept: "*/*",
        });
        const cd = res.headers.get("Content-Disposition") ?? "";
        const m = /filename\*?=(?:UTF-8'')?"?([^";]+)"?/i.exec(cd);
        return { blob: await res.blob(), filename: m?.[1] ? decodeURIComponent(m[1]) : `conversation-${id}.${format === "json" ? "json" : "md"}` };
      },
    },
    uploads: {
      upload: (file: File, purpose?: string) => {
        const fd = new FormData();
        fd.append("file", file);
        if (purpose) fd.append("purpose", purpose);
        return c.post<T.UploadOut>("/uploads", fd);
      },
      list: (q?: T.PageParams & { purpose?: string }, s?: Sig) => list<T.UploadOut>("/uploads", q, s),
      get: (id: string, s?: Sig) => c.get<T.UploadOut>(`/uploads/${enc(id)}`, undefined, s),
      download: async (id: string, s?: Sig) =>
        (await c.fetchRaw("GET", `/uploads/${enc(id)}/content`, { signal: s, accept: "*/*" })).blob(),
      delete: (id: string) => c.delete(`/uploads/${enc(id)}`),
    },
    tasks: {
      kinds: (s?: Sig) => c.get<T.TaskKindOut[]>("/tasks/kinds", undefined, s),
      stats: (s?: Sig) => c.get<T.TaskStats>("/tasks/stats", undefined, s),
      create: (b: T.TaskCreate, key?: string) => c.post<T.TaskOut>("/tasks", b, idem(key)),
      list: (q?: T.PageParams & T.TaskListQuery, s?: Sig) => list<T.TaskOut>("/tasks", q, s),
      get: (id: string, s?: Sig) => c.get<T.TaskDetail>(`/tasks/${enc(id)}`, undefined, s),
      cancel: (id: string) => c.post<T.TaskOut>(`/tasks/${enc(id)}/cancel`),
      resume: (id: string) => c.post<T.TaskOut>(`/tasks/${enc(id)}/resume`),
      events: (id: string, q?: { after_seq?: number; limit?: number }, s?: Sig) =>
        c.get<T.TaskEventOut[]>(`/tasks/${enc(id)}/events`, q, s),
      /** SSE with Last-Event-ID resume. Ends after `end`. */
      stream: (
        id: string,
        o: { signal?: Sig; lastEventId?: string | null; onReconnect?: (attempt: number, e: Error) => void } = {},
      ): AsyncGenerator<TypedSseEvent<T.TaskStreamEvent>> =>
        streamEvents<T.TaskStreamEvent>(c, `/tasks/${enc(id)}/events/stream`, {
          signal: o.signal,
          terminal: TASK_TERMINAL,
          resume: { maxRetries: 5, lastEventId: o.lastEventId ?? null },
          onReconnect: o.onReconnect,
        }),
    },
    compute: {
      hardware: (s?: Sig) => c.get<T.HardwareOut>("/compute/hardware", undefined, s),
      status: (s?: Sig) => c.get<T.ComputeStatusOut>("/compute/status", undefined, s),
      limits: (s?: Sig) => c.get<T.ComputeLimits>("/compute/limits", undefined, s),
      updateLimits: (b: T.ComputeLimitsUpdate) => c.put<T.ComputeLimits>("/compute/limits", b),
      decide: (b: T.WorkloadIn) => c.post<T.PlacementDecision>("/compute/decide", b),
    },
    memory: {
      create: (b: T.MemoryCreate, key?: string) => c.post<T.MemoryRecordOut>("/memory/records", b, idem(key)),
      list: (q?: T.PageParams & T.MemoryListQuery, s?: Sig) => list<T.MemoryRecordOut>("/memory/records", q, s),
      get: (id: string, s?: Sig) => c.get<T.MemoryRecordOut>(`/memory/records/${enc(id)}`, undefined, s),
      update: (id: string, b: T.MemoryUpdate) => c.patch<T.MemoryRecordOut>(`/memory/records/${enc(id)}`, b),
      delete: (id: string) => c.delete(`/memory/records/${enc(id)}`),
      verify: (id: string, b: T.VerifyIn) => c.post<T.MemoryRecordOut>(`/memory/records/${enc(id)}/verify`, b),
      release: (id: string) => c.post<T.MemoryRecordOut>(`/memory/records/${enc(id)}/release`),
      search: (b: T.MemorySearchIn, s?: Sig) => c.request<T.MemorySearchHit[]>("POST", "/memory/search", { body: b, signal: s }),
      stats: (s?: Sig) => c.get<T.MemoryStats>("/memory/stats", undefined, s),
      purgeExpired: () => c.post<T.Ok>("/memory/purge-expired"),
    },
    integrations: {
      list: (s?: Sig) => c.get<T.IntegrationOut[]>("/integrations", undefined, s),
      get: (key: string, s?: Sig) => c.get<T.IntegrationOut>(`/integrations/${enc(key)}`, undefined, s),
      test: (key: string) => c.post<T.IntegrationTestOut>(`/integrations/${enc(key)}/test`),
    },
    system: {
      overview: (s?: Sig) => c.get<T.OverviewState>("/overview/state", undefined, s),
      modules: (s?: Sig) => c.get<T.ModuleStatusOut[]>("/system/modules", undefined, s),
      version: (s?: Sig) => c.get<T.VersionOut>("/system/version", undefined, s),
      settings: (s?: Sig) => c.get<T.TenantSettings>("/settings", undefined, s),
      updateSettings: (b: T.SettingsUpdate) => c.patch<T.TenantSettings>("/settings", b),
    },
  };
}

export type Api = ReturnType<typeof createApi>;
/** Default API bound to the shared client. */
export const api: Api = createApi();
