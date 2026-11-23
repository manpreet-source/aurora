"use client";
/** Adapter between the agents page and the shared API client. Paths are relative to /api/v1 (see docs/CONTRACT.md). */
import { apiClient, newIdempotencyKey } from "@/lib/api/client";
import { describeError, isApiError } from "@/lib/api/errors";
import type { Page } from "@/lib/api/types";
import type * as T from "./types";

const c = apiClient;
const enc = encodeURIComponent;
type S = AbortSignal | undefined;

export const agentsApi = {
  list: (q: { status?: string; q?: string; cursor?: string | null }, s?: S) =>
    c.get<Page<T.AgentOut>>("/agents", { limit: 50, ...q }, s),
  get: (id: string, s?: S) => c.get<T.AgentOut>(`/agents/${enc(id)}`, undefined, s),
  create: (b: T.AgentCreate) => c.post<T.AgentOut>("/agents", b, { idempotencyKey: newIdempotencyKey() }),
  validate: (b: T.AgentCreate) => c.post<T.ValidateOut>("/agents/validate", b),
  update: (id: string, b: T.AgentUpdate) => c.patch<T.AgentOut>(`/agents/${enc(id)}`, b),
  versions: (id: string, s?: S) => c.get<T.AgentVersionOut[]>(`/agents/${enc(id)}/versions`, undefined, s),
  enable: (id: string) => c.post<T.AgentOut>(`/agents/${enc(id)}/enable`),
  disable: (id: string) => c.post<T.AgentOut>(`/agents/${enc(id)}/disable`),
  retire: (id: string) => c.delete(`/agents/${enc(id)}`),
  templates: (s?: S) => c.get<T.AgentTemplateOut[]>("/agents/templates", undefined, s),
  instantiate: (tpl: string, b: { key: string; name?: string }) =>
    c.post<T.AgentOut>(`/agents/templates/${enc(tpl)}/instantiate`, b, { idempotencyKey: newIdempotencyKey() }),
  rules: (s?: S) => c.get<T.CollaborationRulesOut>("/agents/collaboration-rules", undefined, s),
  roster: (s?: S) => c.get<T.RosterEntryOut[]>("/agent-roster", undefined, s),
  seed: () => c.post<T.SeedOut>("/agent-roster/seed"),
  invoke: (key: string, b: T.InvokeIn) => c.post<T.InvokeOut>(`/agent-roster/${enc(key)}/invoke`, b),
  runs: (q: { status?: string; agent?: string; cursor?: string | null }, s?: S) =>
    c.get<Page<T.AgentRunOut>>("/agent-runs", { limit: 25, ...q }, s),
  run: (id: string, s?: S) => c.get<T.AgentRunOut>(`/agent-runs/${enc(id)}`, undefined, s),
  messages: (id: string, q: { cursor?: string | null }, s?: S) =>
    c.get<Page<T.AgentMessageOut>>(`/agent-runs/${enc(id)}/messages`, { limit: 100, ...q }, s),
  graph: (id: string, s?: S) => c.get<T.DelegationGraphOut>(`/agent-runs/${enc(id)}/graph`, undefined, s),
  conflicts: (id: string, s?: S) => c.get<T.ConflictOut[]>(`/agent-runs/${enc(id)}/conflicts`, undefined, s),
  cancelRun: (id: string) => c.post<T.AgentRunOut>(`/agent-runs/${enc(id)}/cancel`),
  resolveConflict: (id: string, b: { resolution: string; chosen_agent?: string | null }) =>
    c.post<T.ConflictOut>(`/agent-conflicts/${enc(id)}/resolve`, b),
  startWorkflow: (b: T.WorkflowCreate) => c.post<T.WorkflowOut>("/agent-workflows", b, { idempotencyKey: newIdempotencyKey() }),
  workflows: (q: { status?: string; cursor?: string | null }, s?: S) =>
    c.get<Page<T.WorkflowOut>>("/agent-workflows", { limit: 15, ...q }, s),
  workflow: (id: string, s?: S) => c.get<T.WorkflowOut>(`/agent-workflows/${enc(id)}`, undefined, s),
  cancelWorkflow: (id: string) => c.post<T.WorkflowOut>(`/agent-workflows/${enc(id)}/cancel`),
  resumeWorkflow: (id: string, approval_id: string) => c.post<T.WorkflowOut>(`/agent-workflows/${enc(id)}/resume`, { approval_id }),
  stats: (q: { since?: string; until?: string }, s?: S) => c.get<T.AgentStatsList>("/agent-analytics/agents", q, s),
  compare: (b: { agent_keys: string[]; since?: string; until?: string }) => c.post<T.CompareOut>("/agent-analytics/compare", b),
  modes: (s?: S) => c.get<T.ModeOut[]>("/collab/modes", undefined, s),
  collabSettings: (s?: S) => c.get<T.CollabSettingsOut>("/collab/settings", undefined, s),
  setCollabSettings: (b: { default_mode: string }) => c.put<T.CollabSettingsOut>("/collab/settings", b),
};

export interface ErrInfo { message: string; status?: number; requestId?: string | null }
export function toErr(e: unknown): ErrInfo {
  return { message: describeError(e), status: isApiError(e) ? e.status : undefined, requestId: isApiError(e) ? e.requestId : null };
}
