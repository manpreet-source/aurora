"use client";
/**
 * Self-improvement data layer: typed calls for evo_pipeline, evo_release, training and the eval/security reads they need.
 * Shapes mirror backend/aurora/contracts/{evo_pipeline,evo_release,training,eval_bench}.py. Paths are relative to /api/v1.
 */
import { useCallback, useEffect, useRef, useState } from "react";
import { apiClient } from "@/lib/api/client";
import { describeError, isAbortError, isApiError } from "@/lib/api/errors";
import { mergePage } from "@/lib/api/query";
import type { ApprovalOut, MeOut, Page } from "@/lib/api/types";

type Sig = AbortSignal | undefined;
type Obj = Record<string, unknown>;

export type Stage =
  | "observation" | "diagnosis" | "proposal" | "experiment" | "benchmark" | "security_review" | "approval"
  | "deployment" | "monitoring" | "rejected" | "rolled_back" | "completed";
export type CandidateKind = "prompt" | "config" | "routing" | "code";
export type ObservationSource = "failed_task" | "tool_failure" | "low_eval_score" | "agent_failure" | "human_feedback";
export type ReleaseStatus = "pending_approval" | "staged" | "active" | "monitoring" | "rolled_back" | "failed" | "completed";
export type JobState = "queued" | "running" | "succeeded" | "failed" | "cancelled";
export type ModelStage = "candidate" | "validated" | "active" | "retired";
export type Availability = "available" | "simulation" | "unverified" | "not_configured" | "unavailable";

export interface ObservationOut { id: string; source: ObservationSource; ref_module: string; ref_id: string; summary: string; severity: string; proposal_id?: string | null; created_at: string }
export interface ScanOut { created: number; skipped_existing: number; observations: ObservationOut[] }
export interface ProposalOut {
  id: string; title: string; stage: Stage; kind: CandidateKind; target: string; change: Obj; diagnosis: string; rationale: string;
  observation_ids: string[]; baseline_run_id?: string | null; candidate_run_id?: string | null; sandbox_run_id?: string | null;
  security_review_id?: string | null; approval_id?: string | null; release_id?: string | null; deployable: boolean; proposed_by: string;
  approved_by?: string | null; rejection_reason?: string | null; created_at: string; updated_at: string;
}
export interface ProposalCreate { title: string; observation_ids: string[]; diagnosis: string; kind: CandidateKind; target: string; change: Obj; rationale?: string }
export interface EvidenceOut {
  proposal_id: string; observations: ObservationOut[]; baseline: Obj | null; candidate: Obj | null; comparison: Obj | null;
  security_review: Obj | null; sandbox: Obj | null; stage_history: Obj[];
}
export interface SuiteScore { suite_key: string; category: string; total: number; executed: number; passed: number; failed: number; errors: number; score: number | null; version: string }
export interface BaselineOut { id: string; label: string; run_id: string; scores: SuiteScore[]; simulated: boolean; created_by: string; created_at: string }
export interface SuiteOut { key: string; [k: string]: unknown }
export interface ReleaseOut {
  id: string; proposal_id: string; target: string; target_key: string; status: ReleaseStatus; stages: number[]; current_stage_index: number;
  config_version: number; previous_version: number | null; change: Obj; approval_id: string; approved_by: string; rollback_reason?: string | null;
  auto_rolled_back?: boolean; created_by: string; created_at: string; updated_at: string;
}
export interface MonitorOut {
  release_id: string; baseline_metrics: Record<string, number | null>; current_metrics: Record<string, number | null>; samples: number;
  regression_detected: boolean | null; thresholds: Record<string, number>; recommendation: string;
}
export interface DeploymentEventOut { id: string; release_id: string; event: string; detail: Obj; actor_id: string | null; created_at: string }
export interface ConfigVersionOut { target: string; target_key: string; version: number; value: Obj; release_id: string | null; active: boolean; created_at: string }
export interface TrainerOut { name: string; description: string; availability: Availability; requires_gpu: boolean; config_schema: Obj; detail?: string }
export interface DatasetOut { id: string; name: string; [k: string]: unknown }
export interface JobOut {
  id: string; name: string; dataset_id: string; trainer: string; config: Obj; state: JobState; task_id: string | null; metrics: Obj;
  model_id?: string | null; error?: string | null; simulated?: boolean; created_by: string; created_at: string; finished_at?: string | null;
}
export interface CheckpointOut { id: string; job_id: string; epoch: number; metrics: Record<string, number>; object_id: string | null; sha256: string; created_at: string }
export interface ModelVersionOut {
  id: string; name: string; version: number; trainer: string; job_id: string; stage: ModelStage; metrics: Obj; regression: Obj | null;
  object_id: string | null; sha256: string; created_at: string;
}
export interface CompareModelsOut { a: string; b: string; metrics_a: Obj; metrics_b: Obj; deltas: Record<string, number | null>; comparable: boolean; notes: string[] }
export interface RegressionOut { model_id: string; passed: boolean | null; detail: Obj }
export interface RollbackOut { name: string; restored_version: number; previous_active_version: number | null }
export interface SandboxRunOut { id: string; status: string; backend: string; refused_reason?: string | null; [k: string]: unknown }

const q = (p?: object) => p as Record<string, string | number | undefined>;
const enc = encodeURIComponent;

export const selfApi = {
  me: (s?: Sig) => apiClient.get<MeOut>("/auth/me", undefined, s),
  // evo_pipeline
  observations: (p: { cursor?: string | null; source?: string }, s?: Sig) => apiClient.get<Page<ObservationOut>>("/evolution/observations", q({ limit: 25, ...p }), s),
  scan: (b: { since_hours?: number; min_eval_score?: number }) => apiClient.post<ScanOut>("/evolution/observations/scan", b),
  proposals: (p: { cursor?: string | null; stage?: string; kind?: string }, s?: Sig) => apiClient.get<Page<ProposalOut>>("/evolution/proposals", q({ limit: 25, ...p }), s),
  createProposal: (b: ProposalCreate) => apiClient.post<ProposalOut>("/evolution/proposals", b),
  proposal: (id: string, s?: Sig) => apiClient.get<ProposalOut>(`/evolution/proposals/${enc(id)}`, undefined, s),
  advance: (id: string, b: { to_stage: Stage; note?: string | null }) => apiClient.post<ProposalOut>(`/evolution/proposals/${enc(id)}/advance`, b),
  experiment: (id: string, b: { suite_keys: string[]; limit_items?: number | null }) => apiClient.post<ProposalOut>(`/evolution/proposals/${enc(id)}/experiment`, b),
  sandbox: (id: string, b: { code: string; tests?: string | null; language?: string }) => apiClient.post<SandboxRunOut>(`/evolution/proposals/${enc(id)}/sandbox`, b),
  securityReview: (id: string, b: { verdict: "pass" | "fail"; findings?: string[]; notes?: string }) => apiClient.post<ProposalOut>(`/evolution/proposals/${enc(id)}/security-review`, b),
  approve: (id: string, b: { approval_id: string; note?: string | null }) => apiClient.post<ProposalOut>(`/evolution/proposals/${enc(id)}/approve`, b),
  reject: (id: string, b: { reason: string }) => apiClient.post<ProposalOut>(`/evolution/proposals/${enc(id)}/reject`, b),
  evidence: (id: string, s?: Sig) => apiClient.get<EvidenceOut>(`/evolution/proposals/${enc(id)}/evidence`, undefined, s),
  // eval + security reads
  baselines: (s?: Sig) => apiClient.get<BaselineOut[]>("/eval/baselines", undefined, s),
  suites: (s?: Sig) => apiClient.get<SuiteOut[]>("/eval/suites", undefined, s),
  approvedApprovals: (s?: Sig) => apiClient.get<Page<ApprovalOut>>("/security/approvals", { limit: 50, status: "approved" }, s),
  // evo_release
  releases: (p: { cursor?: string | null; status?: string }, s?: Sig) => apiClient.get<Page<ReleaseOut>>("/evolution/releases", q({ limit: 25, ...p }), s),
  release: (id: string, s?: Sig) => apiClient.get<ReleaseOut>(`/evolution/releases/${enc(id)}`, undefined, s),
  createRelease: (b: { proposal_id: string; approval_id: string; stages?: number[] }) => apiClient.post<ReleaseOut>("/evolution/releases", b),
  advanceRelease: (id: string, b: { note?: string | null }) => apiClient.post<ReleaseOut>(`/evolution/releases/${enc(id)}/advance`, b),
  rollbackRelease: (id: string, b: { reason: string }) => apiClient.post<ReleaseOut>(`/evolution/releases/${enc(id)}/rollback`, b),
  monitor: (id: string, s?: Sig) => apiClient.get<MonitorOut>(`/evolution/releases/${enc(id)}/monitor`, undefined, s),
  check: (id: string) => apiClient.post<MonitorOut>(`/evolution/releases/${enc(id)}/check`),
  events: (id: string, s?: Sig) => apiClient.get<DeploymentEventOut[]>(`/evolution/releases/${enc(id)}/events`, undefined, s),
  config: (s?: Sig) => apiClient.get<ConfigVersionOut[]>("/evolution/config", undefined, s),
  // training
  trainers: (s?: Sig) => apiClient.get<TrainerOut[]>("/training/trainers", undefined, s),
  datasets: (p: { cursor?: string | null }, s?: Sig) => apiClient.get<Page<DatasetOut>>("/training/datasets", q({ limit: 50, ...p }), s),
  jobs: (p: { cursor?: string | null; state?: string }, s?: Sig) => apiClient.get<Page<JobOut>>("/training/jobs", q({ limit: 25, ...p }), s),
  createJob: (b: { name: string; dataset_id: string; trainer?: string; config?: Obj }) => apiClient.post<JobOut>("/training/jobs", b),
  cancelJob: (id: string) => apiClient.post<JobOut>(`/training/jobs/${enc(id)}/cancel`),
  checkpoints: (id: string, s?: Sig) => apiClient.get<CheckpointOut[]>(`/training/jobs/${enc(id)}/checkpoints`, undefined, s),
  models: (p: { cursor?: string | null; stage?: string }, s?: Sig) => apiClient.get<Page<ModelVersionOut>>("/training/models", q({ limit: 25, ...p }), s),
  setStage: (id: string, b: { stage: ModelStage; approval_id?: string | null }) => apiClient.post<ModelVersionOut>(`/training/models/${enc(id)}/stage`, b),
  compareModels: (id: string, b: { other_id: string }) => apiClient.post<CompareModelsOut>(`/training/models/${enc(id)}/compare`, b),
  regression: (id: string) => apiClient.post<RegressionOut>(`/training/models/${enc(id)}/regression-test`),
  rollbackModel: (id: string, b: { stage: ModelStage; approval_id?: string | null }) => apiClient.post<RollbackOut>(`/training/models/${enc(id)}/rollback`, b),
};

export interface ErrInfo { message: string; status?: number; code?: string; requestId?: string | null; approvalId?: string | null }
export function toErr(e: unknown): ErrInfo {
  if (!isApiError(e)) return { message: describeError(e) };
  const d = e.details as { approval_id?: unknown } | null | undefined;
  return {
    message: describeError(e), status: e.status, code: e.code, requestId: e.requestId,
    approvalId: e.code === "approval_required" && typeof d?.approval_id === "string" ? d.approval_id : null,
  };
}
export const can = (perms: readonly string[] | undefined, p: string): boolean => !!perms && (perms.includes("*") || perms.includes(p));

export interface Loaded<T> { data: T | null; error: ErrInfo | null; loading: boolean; reload: () => void }
export function useLoad<T>(fn: (s: AbortSignal) => Promise<T>, key: string, enabled = true): Loaded<T> {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<ErrInfo | null>(null);
  const [loading, setLoading] = useState(enabled);
  const [tick, setTick] = useState(0);
  const fnRef = useRef(fn);
  fnRef.current = fn;
  useEffect(() => {
    if (!enabled) { setLoading(false); return; }
    const ac = new AbortController();
    setLoading(true);
    fnRef.current(ac.signal)
      .then((d) => { setData(d); setError(null); })
      .catch((e) => { if (!isAbortError(e)) setError(toErr(e)); })
      .finally(() => { if (!ac.signal.aborted) setLoading(false); });
    return () => ac.abort();
  }, [key, tick, enabled]);
  return { data, error, loading, reload: useCallback(() => setTick((t) => t + 1), []) };
}

export interface Paged<T> { items: T[]; error: ErrInfo | null; loading: boolean; hasMore: boolean; loadingMore: boolean; more: () => void; reload: () => void }
export function usePaged<T extends { id: string }>(fetchPage: (cursor: string | null, s: AbortSignal) => Promise<Page<T>>, key: string): Paged<T> {
  const [items, setItems] = useState<T[]>([]);
  const [cursor, setCursor] = useState<string | null>(null);
  const [error, setError] = useState<ErrInfo | null>(null);
  const [loading, setLoading] = useState(true);
  const [loadingMore, setLoadingMore] = useState(false);
  const [tick, setTick] = useState(0);
  const fnRef = useRef(fetchPage);
  fnRef.current = fetchPage;
  const acRef = useRef<AbortController | null>(null);
  useEffect(() => {
    const ac = new AbortController();
    acRef.current = ac;
    setLoading(true);
    fnRef.current(null, ac.signal)
      .then((p) => { setItems(p.items); setCursor(p.next_cursor); setError(null); })
      .catch((e) => { if (!isAbortError(e)) setError(toErr(e)); })
      .finally(() => { if (!ac.signal.aborted) setLoading(false); });
    return () => ac.abort();
  }, [key, tick]);
  const more = useCallback(() => {
    if (!cursor || !acRef.current) return;
    const s = acRef.current.signal;
    setLoadingMore(true);
    fnRef.current(cursor, s)
      .then((p) => { setItems((xs) => mergePage(xs, p.items, (t) => t.id)); setCursor(p.next_cursor); })
      .catch((e) => { if (!isAbortError(e)) setError(toErr(e)); })
      .finally(() => setLoadingMore(false));
  }, [cursor]);
  return { items, error, loading, hasMore: cursor !== null, loadingMore, more, reload: useCallback(() => setTick((t) => t + 1), []) };
}
