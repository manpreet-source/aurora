/** Mirrors backend/aurora/contracts/learning_sched.py, learning_reports.py, learning_validation.py (stats). */
export type Cadence = "manual" | "interval" | "daily" | "weekly" | "monthly";
export type JobStatus = "active" | "paused" | "disabled";
export type RunStatus = "scheduled" | "running" | "succeeded" | "failed" | "skipped_budget" | "skipped_stopped" | "cancelled";
export type Period = "daily" | "weekly" | "monthly";

export interface FailurePolicy { max_retries: number; backoff_seconds: number; pause_after_consecutive_failures: number }
export interface JobBudget { max_cost_usd_per_run: number | null; max_tokens_per_run: number | null; max_runs_per_day: number | null }

export interface JobOut {
  id: string;
  name: string;
  workflow: string;
  cadence: Cadence;
  interval_minutes: number | null;
  hour_utc: number;
  weekday: number | null;
  day_of_month: number | null;
  params: Record<string, unknown>;
  failure_policy: FailurePolicy;
  budget: JobBudget;
  status: JobStatus;
  next_run_at: string | null;
  last_run_at: string | null;
  last_status: RunStatus | null;
  consecutive_failures: number;
  created_by: string;
  created_at: string;
}

export interface JobCreate {
  name: string;
  workflow: string;
  cadence: Cadence;
  interval_minutes?: number | null;
  hour_utc?: number;
  weekday?: number | null;
  day_of_month?: number | null;
  budget?: Partial<JobBudget>;
}

export interface JobRunOut {
  id: string;
  job_id: string;
  job_name: string;
  status: RunStatus;
  task_id: string | null;
  attempt: number;
  scheduled_for: string;
  started_at: string | null;
  finished_at: string | null;
  cost_usd: number | null;
  result: Record<string, unknown> | null;
  error: string | null;
}

export interface WorkflowDefOut {
  key: string;
  label: string;
  cadence_hint: Cadence;
  task_kind: string;
  description: string;
  default_params: Record<string, unknown>;
  available: boolean;
  unavailable_reason: string | null;
}

export interface SchedulerStatusOut {
  running: boolean;
  resumable: boolean;
  last_tick_at: string | null;
  tick_seconds: number;
  jobs_total: number;
  jobs_active: number;
  jobs_due: number;
  note: string;
}

export interface MetricBlock {
  jobs_run: number;
  jobs_failed: number;
  sources_processed: number;
  records_created: number;
  records_rejected: number;
  top_reject_reasons: Record<string, unknown>[];
  evaluations_run: number;
  latest_scores: Record<string, unknown>[];
  cost_usd: number;
  tokens: number;
  simulated_requests: number;
}

export interface LearningReportOut {
  id: string;
  period: Period;
  period_start: string;
  period_end: string;
  empty: boolean;
  summary: string;
  metrics: MetricBlock;
  sections: { title?: string; markdown?: string; record_refs?: unknown[] }[];
  created_by: string | null;
  created_at: string;
}

export interface LearningReportListItem {
  id: string;
  period: Period;
  period_start: string;
  period_end: string;
  empty: boolean;
  created_at: string;
}

export interface ValidationStatsOut {
  total: number;
  by_status: Record<string, number>;
  top_reject_reasons: Record<string, unknown>[];
}
