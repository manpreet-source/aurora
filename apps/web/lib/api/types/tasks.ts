/** tasks + compute contracts. */
import type { BudgetEnvelope } from "./ops";
import type { ISODateTime, JsonObject, UUID } from "./common";

export type TaskStatus =
  | "queued"
  | "running"
  | "waiting_approval"
  | "paused"
  | "succeeded"
  | "failed"
  | "cancelled"
  | "interrupted";
export const TERMINAL_TASK_STATUSES: ReadonlySet<string> = new Set(["succeeded", "failed", "cancelled"]);
export const isTerminalTaskStatus = (s: string): boolean => TERMINAL_TASK_STATUSES.has(s);

export interface TaskCreate {
  kind: string;
  title: string;
  input?: JsonObject;
  priority?: number;
  budget?: BudgetEnvelope | null;
}
export interface TaskStepOut {
  index: number;
  name: string;
  status: string;
  started_at: ISODateTime | null;
  finished_at: ISODateTime | null;
  detail: string | null;
}
export interface TaskOut {
  id: UUID;
  kind: string;
  title: string;
  status: TaskStatus;
  priority: number;
  /** 0..1 */
  progress: number;
  created_by: UUID;
  input: JsonObject;
  result: JsonObject | null;
  error: string | null;
  attempt: number;
  checkpoint: JsonObject | null;
  created_at: ISODateTime;
  started_at: ISODateTime | null;
  finished_at: ISODateTime | null;
  updated_at: ISODateTime;
}
/** Reads the honesty marker an llm.complete task stores in its result: `simulated` and `model.label`. */
export function taskSimulation(result: JsonObject | null): { simulated: boolean; label: string | null } {
  if (!result) return { simulated: false, label: null };
  const model = result["model"];
  const m = model && typeof model === "object" && !Array.isArray(model) ? (model as JsonObject) : null;
  const simulated = result["simulated"] === true || m?.["simulated"] === true;
  const label = m && typeof m["label"] === "string" ? (m["label"] as string) : null;
  return { simulated, label };
}
export interface TaskDetail extends TaskOut {
  steps: TaskStepOut[];
}
export interface TaskEventOut {
  seq: number;
  task_id: UUID;
  type: string;
  data: JsonObject;
  ts: ISODateTime;
}
export interface TaskKindOut {
  kind: string;
  description: string;
  input_schema: JsonObject;
  risk_level: string;
  maturity: string;
}
export interface TaskStats {
  counts_by_status: Record<string, number>;
  avg_duration_seconds: number | null;
  success_rate_7d: number | null;
}
export interface TaskListQuery {
  status?: TaskStatus;
  kind?: string;
  q?: string;
}
/** Task SSE events (CONTRACT section 7). `end` closes the stream. */
export type TaskStreamEvent =
  | { type: "status"; data: { status: TaskStatus } }
  | { type: "progress"; data: { progress: number; message?: string } }
  | { type: "step"; data: { index: number; name: string; status: string; detail?: string } }
  | { type: "log"; data: { level: string; message: string } }
  | { type: "result"; data: JsonObject }
  | { type: "error"; data: { message: string } }
  | { type: "end"; data: JsonObject };

// compute
export interface GpuInfo {
  vendor: string;
  name: string;
  memory_mb: number | null;
  backend: string;
}
export interface HardwareOut {
  cpu_model: string;
  cpu_logical: number;
  cpu_physical: number | null;
  ram_total_mb: number;
  disk_total_gb: number;
  disk_free_gb: number;
  os: string;
  arch: string;
  python: string;
  gpus: GpuInfo[];
  accelerator: string;
  detected_at: ISODateTime;
}
export interface ComputeStatusOut {
  cpu_percent: number;
  ram_percent: number;
  ram_available_mb: number;
  load_avg_1m: number | null;
  active_leases: number;
  queued: number;
  cloud_enabled: boolean;
  sampled_at: ISODateTime;
}
export interface ComputeLimits {
  max_concurrent_tasks: number;
  max_cpu_percent: number;
  max_ram_percent: number;
  cloud_enabled: boolean;
  cloud_requires_approval: boolean;
}
export type ComputeLimitsUpdate = Partial<ComputeLimits>;
export type Sensitivity = "public" | "internal" | "confidential";
export interface WorkloadIn {
  kind: string;
  est_memory_mb?: number;
  est_tokens?: number;
  needs_gpu?: boolean;
  latency_sensitive?: boolean;
  data_sensitivity?: Sensitivity;
}
export type PlacementTarget = "local" | "cloud" | "queue" | "deny";
export interface PlacementDecision {
  target: PlacementTarget;
  reason: string;
  requires_approval: boolean;
  constraints: Record<string, number | string | boolean>;
  cloud_available: boolean;
}
