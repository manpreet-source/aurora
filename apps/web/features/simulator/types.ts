/** Mirrors backend/aurora/contracts/sim_core.py. Results describe a MODEL, never reality. */
export type SimRunState = "queued" | "running" | "succeeded" | "failed" | "cancelled";
export type Availability = "available" | "simulation" | "unverified" | "not_configured" | "unavailable";
export type Json = Record<string, unknown>;

export interface ScenarioCreate {
  name: string;
  domain: string;
  parameters: Json;
  assumptions: string;
  validation_notes: string;
  description: string;
}
export interface ScenarioOut extends ScenarioCreate {
  id: string;
  version: number;
  run_count: number;
  created_at: string;
  updated_at: string;
}
export interface ValidateScenarioOut {
  valid: boolean;
  errors: string[];
  normalised_parameters: Json | null;
}
export interface SimRunOut {
  id: string;
  scenario_id: string;
  scenario_version: number;
  domain: string;
  state: SimRunState;
  seed: number;
  parameters: Json;
  summary: Json;
  series_keys: string[];
  mode: string;
  assumptions: string;
  duration_ms: number | null;
  task_id: string | null;
  error: string | null;
  created_at: string;
}
export interface CompareRow {
  key: string;
  values: Record<string, number | null>;
  spread?: number | null;
}
export interface CompareRunsOut {
  run_ids: string[];
  rows: CompareRow[];
  same_scenario: boolean;
  notes: string[];
}
export interface DomainParam {
  name: string;
  type: string;
  default: unknown;
  min: number | null;
  max: number | null;
  unit: string | null;
  description: string;
}
export interface SimDomainOut {
  name: string;
  label: string;
  category: string;
  availability: Availability;
  parameters: DomainParam[];
  assumptions: string;
  analytic_checks: string[];
  detail: string;
}
export interface SimEngineStatusOut {
  mode: string;
  domains: number;
  external_engines: Record<string, Availability>;
}
export interface SeriesOut {
  run_id: string;
  mode: string;
  state: SimRunState;
  seed: number;
  result_hash: string | null;
  series: Record<string, number[]>;
  tables: Record<string, Json[]>;
}
