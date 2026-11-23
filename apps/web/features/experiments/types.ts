/** Mirrors backend/aurora/contracts/experiments.py. Keep in sync with the contract; do not extend. */
export type ExperimentStatus = "draft" | "running" | "completed" | "failed" | "cancelled";
export type RunState = "queued" | "running" | "succeeded" | "failed" | "cancelled";

export interface ExperimentCreate {
  title: string;
  question: string;
  hypothesis: string;
  references: string[];
  baseline: string;
  config: Record<string, unknown>;
  dataset_version_id: string | null;
  metrics: string[];
  executor: string;
}
export type ExperimentUpdate = Partial<Omit<ExperimentCreate, "executor" | "dataset_version_id">> & { limitations?: string };

export interface ExperimentOut {
  id: string;
  title: string;
  question: string;
  hypothesis: string;
  references: string[];
  baseline: string;
  config: Record<string, unknown>;
  dataset_version_id: string | null;
  metrics: string[];
  executor: string;
  project_id: string | null;
  status: ExperimentStatus;
  limitations: string;
  conclusion: string | null;
  run_count: number;
  reproducible: boolean | null;
  created_by: string;
  created_at: string;
  completed_at: string | null;
}

export interface ReproInfo {
  seed: number | null;
  env_hash: string;
  python: string;
  packages: Record<string, string>;
  config_hash: string;
  dataset_version_id: string | null;
  code_ref: string | null;
}

export interface RunOut {
  id: string;
  experiment_id: string;
  state: RunState;
  seed: number;
  config: Record<string, unknown>;
  results: Record<string, unknown>;
  repro: ReproInfo | null;
  task_id: string | null;
  simulated: boolean;
  error: string | null;
  reproduction_of: string | null;
  created_at: string;
  finished_at: string | null;
}

export interface CompleteIn {
  conclusion: string;
  limitations: string;
  based_on_run_ids: string[];
}
export interface ReproduceOut {
  original_run_id: string;
  new_run_id: string;
  task_id: string | null;
}
export interface ReproductionCheckOut {
  original_run_id: string;
  reproduction_run_id: string;
  reproducible: boolean;
  same_env_hash: boolean;
  metric_diffs: Record<string, number | null>;
  tolerance: number;
}

export interface DatasetCreate {
  name: string;
  description: string;
  license: string;
  source: string;
}
export interface DatasetOut extends DatasetCreate {
  id: string;
  latest_version: number;
  created_by: string;
  created_at: string;
}
export interface DatasetVersionCreate {
  content_ref: string;
  sha256: string | null;
  row_count: number | null;
  notes: string;
}
export interface DatasetVersionOut {
  id: string;
  dataset_id: string;
  version: number;
  content_ref: string;
  sha256: string | null;
  row_count: number | null;
  notes: string;
  created_at: string;
}

export interface ProgressOut {
  total: number;
  draft: number;
  ongoing: number;
  completed: number;
  failed: number;
  reproducible: number;
  not_yet_reproduced: number;
  recent: { id: string; title: string; status: string; updated_at: string }[];
}
