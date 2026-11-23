/** gateway_providers + gateway_routing contracts. */
import type { ISODateTime, JsonObject, UUID } from "./common";

export type ProviderKind = "openai_compatible" | "anthropic" | "local_fallback";
export type ProviderStatus = "unconfigured" | "healthy" | "degraded" | "down";

export interface ProviderOut {
  id: UUID;
  name: string;
  kind: ProviderKind;
  base_url: string | null;
  /** The key itself is never returned. */
  has_api_key: boolean;
  default_model: string | null;
  enabled: boolean;
  status: ProviderStatus;
  status_detail: string;
  simulated: boolean;
  last_checked_at: ISODateTime | null;
  config: JsonObject;
}
export interface ProviderCreate {
  name: string;
  kind: ProviderKind;
  base_url?: string | null;
  /** Write-only. */
  api_key?: string | null;
  default_model?: string | null;
  config?: JsonObject;
}
export interface ProviderUpdate {
  name?: string | null;
  base_url?: string | null;
  api_key?: string | null;
  default_model?: string | null;
  enabled?: boolean | null;
  config?: JsonObject | null;
}
export interface ProviderTestOut {
  ok: boolean;
  status: ProviderStatus;
  detail: string;
  latency_ms: number | null;
  models_found: number | null;
}

export type ModelSource = "discovered" | "manual" | "builtin";
export interface ModelOut {
  id: UUID;
  provider_id: UUID;
  provider_name: string;
  name: string;
  display_name: string;
  capabilities: string[];
  context_window: number | null;
  input_cost_per_1k: number;
  output_cost_per_1k: number;
  enabled: boolean;
  simulated: boolean;
  source: ModelSource;
  health: ProviderStatus;
  discovered_at: ISODateTime | null;
}
export interface ModelCreate {
  provider_id: UUID;
  name: string;
  display_name?: string | null;
  capabilities?: string[];
  context_window?: number | null;
  input_cost_per_1k?: number;
  output_cost_per_1k?: number;
}
export interface ModelUpdate {
  display_name?: string | null;
  enabled?: boolean | null;
  capabilities?: string[] | null;
  context_window?: number | null;
  input_cost_per_1k?: number | null;
  output_cost_per_1k?: number | null;
}
export interface ModelListQuery {
  provider_id?: UUID;
  enabled?: boolean;
  capability?: string;
}
export interface DiscoveryOut {
  providers_checked: number;
  models_added: number;
  models_updated: number;
  errors: Array<Record<string, string>>;
}

export type RoutingStrategy = "local_first" | "cost" | "latency" | "quality";
export interface RoutingPolicyOut {
  strategy: RoutingStrategy;
  default_model_id: UUID | null;
  preference: UUID[];
  allow_simulated_fallback: boolean;
}
export interface RoutingPolicyUpdate {
  strategy?: RoutingStrategy | null;
  default_model_id?: UUID | null;
  preference?: UUID[] | null;
  allow_simulated_fallback?: boolean | null;
}
export interface ResolveIn {
  task_type?: string;
  capabilities?: string[];
  requested_model_id?: UUID | null;
  min_context_window?: number | null;
}
export interface RouteDecision {
  model_id: UUID;
  provider_id: UUID;
  provider_kind: ProviderKind;
  model_name: string;
  simulated: boolean;
  reason: string;
  fallbacks: UUID[];
}
export type CircuitState = "closed" | "open" | "half_open";
export interface CircuitOut {
  provider_id: UUID;
  provider_name: string;
  state: CircuitState;
  consecutive_failures: number;
  opened_at: ISODateTime | null;
  next_probe_at: ISODateTime | null;
  last_error: string | null;
}
export interface UsageBucket {
  key: string;
  requests: number;
  errors: number;
  prompt_tokens: number;
  completion_tokens: number;
  cost_usd: number;
  avg_latency_ms: number;
  p95_latency_ms: number | null;
}
export type UsageGroupBy = "model" | "provider" | "day" | "none";
export interface UsageSummary {
  since: ISODateTime;
  until: ISODateTime;
  group_by: UsageGroupBy;
  totals: UsageBucket;
  buckets: UsageBucket[];
  simulated_requests: number;
}
export interface UsageSummaryQuery {
  since?: string;
  until?: string;
  group_by?: UsageGroupBy;
}
export interface UsagePoint {
  day: string;
  requests: number;
  tokens: number;
  cost_usd: number;
}
