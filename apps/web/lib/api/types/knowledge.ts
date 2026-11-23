/** memory, integrations, system contracts. */
import type { ISODateTime, JsonObject, Maturity, UUID } from "./common";

export type RecordKind = "fact" | "note" | "preference" | "episode" | "document_chunk";
export type Verification = "unverified" | "user_verified" | "source_verified" | "disputed";
export type RecordStatus = "active" | "quarantined" | "expired" | "deleted";
export type RetentionPolicy = "keep" | "ttl" | "session";

export interface SourceRef {
  type: string;
  ref?: string | null;
  note?: string | null;
}
export interface MemoryCreate {
  content: string;
  kind?: RecordKind;
  source: SourceRef;
  verification?: Verification;
  retention?: RetentionPolicy;
  ttl_days?: number | null;
  tags?: string[];
  metadata?: JsonObject;
  shared?: boolean;
}
export interface MemoryUpdate {
  content?: string | null;
  tags?: string[] | null;
  retention?: RetentionPolicy | null;
  ttl_days?: number | null;
  shared?: boolean | null;
}
export interface MemoryRecordOut {
  id: UUID;
  content: string;
  kind: RecordKind;
  source: SourceRef;
  verification: Verification;
  status: RecordStatus;
  quarantine_reason: string | null;
  /** 0..1 */
  trust_score: number;
  retention: RetentionPolicy;
  expires_at: ISODateTime | null;
  tags: string[];
  metadata: JsonObject;
  shared: boolean;
  created_by: UUID;
  created_at: ISODateTime;
  updated_at: ISODateTime;
}
export interface MemoryListQuery {
  kind?: RecordKind;
  verification?: Verification;
  status?: RecordStatus;
  tag?: string;
  q?: string;
}
export interface VerifyIn {
  verification: Verification;
  note?: string | null;
}
export type SearchMode = "hybrid" | "keyword" | "semantic";
export interface MemorySearchIn {
  query: string;
  k?: number;
  mode?: SearchMode;
  kinds?: RecordKind[] | null;
  min_verification?: Verification | null;
  tags?: string[] | null;
}
export interface MemorySearchHit {
  record: MemoryRecordOut;
  score: number;
  keyword_score: number;
  semantic_score: number;
  embedding_model: string;
}
export interface MemoryStats {
  total: number;
  by_kind: Record<string, number>;
  by_verification: Record<string, number>;
  quarantined: number;
  expired_pending_purge: number;
  embedding_model: string;
}

// integrations
export type IntegrationStatus =
  | "connected"
  | "degraded"
  | "error"
  | "not_configured"
  | "unavailable"
  | "planned";
export interface IntegrationOut {
  key: string;
  name: string;
  category: string;
  status: IntegrationStatus;
  detail: string;
  capabilities: string[];
  last_checked_at: ISODateTime | null;
  testable: boolean;
}
export interface IntegrationTestOut {
  key: string;
  ok: boolean;
  status: IntegrationStatus;
  detail: string;
  latency_ms: number | null;
  tested_at: ISODateTime;
}

// system
export type ModuleActivity = "active" | "degraded" | "planned" | "research" | "error" | "skipped";
export interface ModuleStatusOut {
  name: string;
  label: string;
  phase: number;
  maturity: Maturity;
  status: ModuleActivity;
  detail: string;
}
export interface SystemInfo {
  status: "ok" | "degraded" | "down";
  version: string;
  environment: string;
  uptime_seconds: number;
  database: string;
  python: string;
}
export interface TasksSection {
  counts_by_status: Record<string, number>;
  running: number;
  recent: Array<{ id: UUID; title: string; kind: string; status: string; updated_at: ISODateTime }>;
}
export interface ConversationsSection {
  total: number;
  last_activity_at: ISODateTime | null;
}
export interface MemorySection {
  records: number;
  unverified: number;
  quarantined: number;
}
export interface ModelsSection {
  providers_total: number;
  providers_healthy: number;
  models_enabled: number;
  circuits_open: number;
  simulated_only: boolean;
}
export interface SecuritySection {
  stop_active: boolean;
  pending_approvals: number;
  blocked_24h: number;
  findings_24h: number;
}
export interface ComputeSection {
  cpu_percent: number;
  ram_percent: number;
  accelerator: string;
  active_leases: number;
  cloud_enabled: boolean;
}
export interface BudgetsSection {
  tokens_used_today: number;
  cost_usd_today: number;
  budgets_at_risk: number;
}
export interface UsageSection {
  requests: number;
  tokens: number;
  cost_usd: number;
  errors: number;
  simulated_requests: number;
}
export interface AuditSection {
  chain_valid: boolean | null;
  events_total: number;
  last_event_at: ISODateTime | null;
}
export interface IntegrationsSection {
  connected: number;
  not_configured: number;
  unavailable: number;
  degraded_or_error: number;
}
export interface OverviewAlert {
  severity: "info" | "warning" | "critical";
  message: string;
  href: string | null;
}
/** A null section is listed in `unavailable`; render it as unavailable, never invent numbers. */
export interface OverviewState {
  generated_at: ISODateTime;
  system: SystemInfo;
  modules: ModuleStatusOut[];
  tasks: TasksSection | null;
  conversations: ConversationsSection | null;
  memory: MemorySection | null;
  models: ModelsSection | null;
  security: SecuritySection | null;
  compute: ComputeSection | null;
  budgets: BudgetsSection | null;
  usage_24h: UsageSection | null;
  audit: AuditSection | null;
  integrations: IntegrationsSection | null;
  alerts: OverviewAlert[];
  unavailable: string[];
  honesty_notes: string[];
}
export interface TenantSettings {
  default_model_id: UUID | null;
  theme: "dark";
  chat_temperature: number;
  chat_max_tokens: number;
  memory_default_retention_days: number | null;
  require_approval_for_high_risk: boolean;
  audit_retention_days: number;
  allow_cloud_compute: boolean;
}
export interface SettingsUpdate {
  default_model_id?: UUID | null;
  chat_temperature?: number | null;
  chat_max_tokens?: number | null;
  memory_default_retention_days?: number | null;
  require_approval_for_high_risk?: boolean | null;
  allow_cloud_compute?: boolean | null;
}
export interface VersionOut {
  version: string;
  environment: string;
  python: string;
  commit: string | null;
}
