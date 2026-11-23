/** audit, observability, security, budgets contracts. */
import type { ISODateTime, JsonObject, RiskLevel, UUID } from "./common";

// audit
export interface AuditEventOut {
  id: UUID;
  seq: number;
  ts: ISODateTime;
  actor_id: UUID | null;
  action: string;
  resource_type: string | null;
  resource_id: string | null;
  outcome: "success" | "failure" | "denied" | (string & {});
  details: JsonObject;
  request_id: string | null;
  prev_hash: string;
  hash: string;
}
export interface AuditVerifyOut {
  valid: boolean;
  checked: number;
  first_broken_seq: number | null;
  head_hash: string;
}
export interface AuditQuery {
  actor_id?: UUID;
  action?: string;
  resource_type?: string;
  resource_id?: string;
  outcome?: string;
  since?: string;
  until?: string;
}

// observability
export interface LiveOut {
  status: "ok";
}
export type HealthState = "ok" | "degraded" | "down" | "unconfigured";
export interface HealthCheck {
  name: string;
  status: HealthState;
  detail: string;
  latency_ms: number | null;
}
export interface ReadyOut {
  status: "ok" | "degraded" | "down";
  checks: HealthCheck[];
  version: string;
  uptime_seconds: number;
  checked_at: ISODateTime;
}
export interface ModuleHealthOut {
  name: string;
  status: "loaded" | "skipped" | "error";
  detail: string;
}

// security
export type Decision = "allow" | "require_approval" | "deny";
export type ApprovalStatus = "pending" | "approved" | "rejected" | "expired" | "consumed";
export type StopScope = "all" | "tasks" | "generation";
export type ScanVerdict = "clean" | "suspicious" | "blocked";

export interface PolicyOut {
  id: UUID;
  name: string;
  action_pattern: string;
  risk_level: RiskLevel;
  decision: Decision;
  description: string;
  enabled: boolean;
  builtin: boolean;
  updated_at: ISODateTime;
}
export interface PolicyCreate {
  name: string;
  action_pattern: string;
  risk_level: RiskLevel;
  decision: Decision;
  description?: string;
}
export interface PolicyUpdate {
  risk_level?: RiskLevel | null;
  decision?: Decision | null;
  enabled?: boolean | null;
  description?: string | null;
}
export interface EvaluateIn {
  action: string;
  resource?: string | null;
  context?: JsonObject;
}
export interface DecisionOut {
  decision: Decision;
  risk_level: RiskLevel;
  matched_policy_id: UUID | null;
  reasons: string[];
  approval_id: UUID | null;
}
export interface ApprovalOut {
  id: UUID;
  action: string;
  resource: string | null;
  risk_level: RiskLevel;
  status: ApprovalStatus;
  requested_by: UUID;
  decided_by: UUID | null;
  decision_note: string | null;
  context: JsonObject;
  created_at: ISODateTime;
  expires_at: ISODateTime;
  decided_at: ISODateTime | null;
}
export interface ApprovalDecisionIn {
  decision: "approve" | "reject";
  note?: string | null;
}
export interface StopIn {
  scope?: StopScope;
  reason: string;
}
export interface StopStateOut {
  active: boolean;
  scope: StopScope | null;
  reason: string | null;
  engaged_by: UUID | null;
  engaged_at: ISODateTime | null;
}
export interface ScanIn {
  text: string;
  source?: string;
}
export interface Finding {
  rule: string;
  severity: RiskLevel;
  excerpt: string;
  offset: number | null;
}
export interface ScanOut {
  verdict: ScanVerdict;
  findings: Finding[];
  scanner_version: string;
}
export interface FindingRecordOut {
  id: UUID;
  source: string;
  verdict: ScanVerdict;
  rules: string[];
  severity: RiskLevel;
  resource_ref: string | null;
  created_at: ISODateTime;
}
export interface SecurityOverview {
  stop: StopStateOut;
  pending_approvals: number;
  findings_24h: number;
  blocked_24h: number;
  risk_counts_24h: Record<string, number>;
  policies_enabled: number;
}

// budgets
export type BudgetScope = "tenant" | "user" | "task" | "conversation";
export type BudgetPeriod = "day" | "month" | "lifetime";
export interface BudgetOut {
  id: UUID;
  scope: BudgetScope;
  scope_id: UUID | null;
  period: BudgetPeriod;
  max_tokens: number | null;
  max_cost_usd: number | null;
  max_seconds: number | null;
  hard_limit: boolean;
  used_tokens: number;
  used_cost_usd: number;
  used_seconds: number;
  window_start: ISODateTime;
  enabled: boolean;
}
export interface BudgetCreate {
  scope?: BudgetScope;
  scope_id?: UUID | null;
  period?: BudgetPeriod;
  max_tokens?: number | null;
  max_cost_usd?: number | null;
  max_seconds?: number | null;
  hard_limit?: boolean;
}
export interface BudgetUpdate {
  max_tokens?: number | null;
  max_cost_usd?: number | null;
  max_seconds?: number | null;
  hard_limit?: boolean | null;
  enabled?: boolean | null;
}
export interface BudgetCheckIn {
  tokens?: number;
  cost_usd?: number;
  seconds?: number;
  task_id?: UUID | null;
  conversation_id?: UUID | null;
}
export interface BudgetCheckOut {
  allowed: boolean;
  warnings: string[];
  violated_budget_ids: UUID[];
  remaining_tokens: number | null;
  remaining_cost_usd: number | null;
}
export interface BudgetEnvelope {
  max_tokens?: number | null;
  max_cost_usd?: number | null;
  max_seconds?: number | null;
  used_tokens?: number;
  used_cost_usd?: number;
}
