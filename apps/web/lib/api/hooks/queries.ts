"use client";

/** Thin data hooks per backend module. Each returns PollingResult; pass `intervalMs` to poll. */
import { api } from "../endpoints";
import type * as T from "../types";
import { useCursorList } from "./use-cursor-list";
import { useApiQuery, usePolling, type PollingResult } from "./use-polling";

type Poll = { intervalMs?: number; enabled?: boolean };
const q = <R>(fn: (s: AbortSignal) => Promise<R>, key: unknown[], o: Poll = {}): PollingResult<R> =>
  usePolling(fn, { deps: key, intervalMs: o.intervalMs ?? null, enabled: o.enabled });

export const useMe = (o?: Poll) => q((s) => api.auth.me(s), ["me"], o);
export const useOverview = (o: Poll = { intervalMs: 15_000 }) => q((s) => api.system.overview(s), ["overview"], o);
export const useSystemModules = (o?: Poll) => q((s) => api.system.modules(s), ["system.modules"], o);
export const useVersion = (o?: Poll) => q((s) => api.system.version(s), ["version"], o);
export const useSettings = (o?: Poll) => q((s) => api.system.settings(s), ["settings"], o);
export const useReady = (o?: Poll) => q((s) => api.health.ready(s), ["ready"], o);
export const useModuleHealth = (o?: Poll) => q((s) => api.health.modules(s), ["health.modules"], o);

export const useProviders = (o?: Poll) => q((s) => api.providers.list(s), ["providers"], o);
export const useModels = (f?: T.ModelListQuery, o?: Poll) => q((s) => api.models.list(f, s), ["models", f], o);
export const useRoutingPolicy = (o?: Poll) => q((s) => api.routing.policy(s), ["routing.policy"], o);
export const useCircuits = (o?: Poll) => q((s) => api.routing.circuits(s), ["routing.circuits"], o);
export const useUsageSummary = (f?: T.UsageSummaryQuery, o?: Poll) => q((s) => api.usage.summary(f, s), ["usage.summary", f], o);
export const useUsageTimeseries = (days = 7, o?: Poll) => q((s) => api.usage.timeseries(days, s), ["usage.ts", days], o);

export const useSecurityOverview = (o?: Poll) => q((s) => api.security.overview(s), ["security.overview"], o);
export const useStopState = (o: Poll = { intervalMs: 10_000 }) => q((s) => api.security.stopState(s), ["security.stop"], o);
export const usePolicies = (o?: Poll) => q((s) => api.security.policies(s), ["security.policies"], o);
export const useAuditVerify = (o?: Poll) => q((s) => api.audit.verify(s), ["audit.verify"], o);

export const useBudgets = (o?: Poll) => q((s) => api.budgets.list(s), ["budgets"], o);
export const useRoles = (o?: Poll) => q((s) => api.rbac.roles(s), ["rbac.roles"], o);
export const usePermissions = (o?: Poll) => q((s) => api.rbac.permissions(s), ["rbac.permissions"], o);

export const useHardware = (o?: Poll) => q((s) => api.compute.hardware(s), ["compute.hardware"], o);
export const useComputeStatus = (o?: Poll) => q((s) => api.compute.status(s), ["compute.status"], o);
export const useComputeLimits = (o?: Poll) => q((s) => api.compute.limits(s), ["compute.limits"], o);
export const useIntegrations = (o?: Poll) => q((s) => api.integrations.list(s), ["integrations"], o);

export const useMemoryStats = (o?: Poll) => q((s) => api.memory.stats(s), ["memory.stats"], o);
export const useTaskKinds = (o?: Poll) => q((s) => api.tasks.kinds(s), ["tasks.kinds"], o);
export const useTaskStats = (o?: Poll) => q((s) => api.tasks.stats(s), ["tasks.stats"], o);
/** Task detail; stops polling once the task is terminal. */
export const useTask = (id: string | null | undefined, intervalMs = 2000) =>
  usePolling((s) => api.tasks.get(id as string, s), {
    deps: ["task", id],
    enabled: !!id,
    intervalMs,
    stopWhen: (t) => t.status === "succeeded" || t.status === "failed" || t.status === "cancelled",
  });
export const useMessages = (conversationId: string | null | undefined) =>
  useCursorList((c, s) => api.conversations.messages(conversationId as string, { cursor: c, limit: 100 }, s), (m) => m.id, [
    "messages",
    conversationId,
  ], { enabled: !!conversationId });

// cursor-paginated lists
export const useConversations = (f: T.ConversationListQuery = {}) =>
  useCursorList((c, s) => api.conversations.list({ ...f, cursor: c }, s), (x) => x.id, ["conversations", f]);
export const useTasks = (f: T.TaskListQuery = {}) =>
  useCursorList((c, s) => api.tasks.list({ ...f, cursor: c }, s), (x) => x.id, ["tasks", f]);
export const useMemoryRecords = (f: T.MemoryListQuery = {}) =>
  useCursorList((c, s) => api.memory.list({ ...f, cursor: c }, s), (x) => x.id, ["memory", f]);
export const useApprovals = (status?: T.ApprovalStatus) =>
  useCursorList((c, s) => api.security.approvals({ status, cursor: c }, s), (x) => x.id, ["approvals", status]);
export const useFindings = (verdict?: T.ScanVerdict) =>
  useCursorList((c, s) => api.security.findings({ verdict, cursor: c }, s), (x) => x.id, ["findings", verdict]);
export const useAuditEvents = (f: T.AuditQuery = {}) =>
  useCursorList((c, s) => api.audit.events({ ...f, cursor: c }, s), (x) => x.id, ["audit", f]);
export const useUsers = (search?: string) =>
  useCursorList((c, s) => api.users.list({ q: search, cursor: c }, s), (x) => x.id, ["users", search]);

export { useApiQuery };
