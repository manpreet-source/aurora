// Copied verbatim from docs/contract.generated.d.ts (generated from backend/aurora/contracts). Do not hand-edit; re-copy on contract change.

export type AdapterKind = "simulated" | "real";

export interface AdapterOut {
  name: string;
  kind: AdapterKind;
  availability: Availability;
  description: string;
  supported_actions: Array<string>;
  detail?: string;
}

export interface AdvanceStageIn {
  note?: string | null;
}

export interface AgentConfig {
  system_prompt?: string;
  model_id?: string | null;
  temperature?: number;
  max_tokens?: number;
  max_steps?: number;
  max_tool_calls?: number;
  timeout_seconds?: number;
  extra?: Record<string, unknown>;
}

export interface AgentCreate {
  key: string;
  name: string;
  description?: string;
  role?: string;
  template_key?: string | null;
  scopes?: Array<string>;
  tool_allowlist?: Array<string>;
  config?: AgentConfig;
  collaboration?: CollaborationRules;
  risk_ceiling?: RiskLevel;
}

export interface AgentMessage {
  id?: string | null;
  run_id: string;
  type: MessageType;
  sender: string;
  recipient: string;
  content?: string;
  payload?: Record<string, unknown>;
  parent_message_id?: string | null;
  depth?: number;
  created_at?: string | null;
}

export interface AgentMessageOut {
  id: string;
  run_id: string;
  type: MessageType;
  sender: string;
  recipient: string;
  content?: string;
  payload?: Record<string, unknown>;
  parent_message_id?: string | null;
  depth?: number;
  created_at: string;
  scan_verdict?: string | null;
  untrusted?: boolean;
}

export interface AgentOut {
  id: string;
  identity_id: string;
  key: string;
  name: string;
  description: string;
  role: string;
  template_key: string | null;
  status: AgentStatus;
  version: number;
  scopes: Array<string>;
  tool_allowlist: Array<string>;
  config: AgentConfig;
  collaboration: CollaborationRules;
  risk_ceiling: RiskLevel;
  builtin?: boolean;
  created_by?: string | null;
  created_at: string;
  updated_at: string;
}

export interface AgentRunOut {
  id: string;
  goal: string;
  entry_agent: string;
  status: agent_messages_RunStatus;
  limits: RunLimits;
  counters: RunCounters;
  workflow_id?: string | null;
  task_id?: string | null;
  error?: string | null;
  result?: Record<string, unknown> | null;
  simulated?: boolean;
  created_by: string;
  created_at: string;
  finished_at?: string | null;
}

export interface AgentStatsList {
  since: string;
  until: string;
  items: Array<AgentStatsOut>;
  notes?: Array<string>;
}

export interface AgentStatsOut {
  agent_key: string;
  runs: number;
  successes: number;
  failures: number;
  reliability?: number | null;
  accuracy?: number | null;
  accuracy_n?: number;
  avg_latency_ms?: number | null;
  p95_latency_ms?: number | null;
  cost_usd?: number | null;
  total_tokens?: number | null;
  tool_calls?: number;
  collaboration_quality?: number | null;
  delegations?: number;
  conflicts?: number;
  simulated_runs?: number;
}

export type AgentStatus = "draft" | "enabled" | "disabled" | "retired";

export interface AgentTemplateOut {
  key: string;
  name: string;
  description: string;
  role: string;
  scopes: Array<string>;
  tool_allowlist: Array<string>;
  config: AgentConfig;
  collaboration: CollaborationRules;
  risk_ceiling: RiskLevel;
}

export interface AgentUpdate {
  name?: string | null;
  description?: string | null;
  role?: string | null;
  scopes?: Array<string> | null;
  tool_allowlist?: Array<string> | null;
  config?: AgentConfig | null;
  collaboration?: CollaborationRules | null;
  risk_ceiling?: RiskLevel | null;
  change_note?: string | null;
}

export interface AgentVersionOut {
  agent_id: string;
  version: number;
  snapshot: Record<string, unknown>;
  change_note: string | null;
  created_by: string | null;
  created_at: string;
}

export interface AllowlistIn {
  tools: Array<string>;
}

export interface AllowlistOut {
  agent_key: string;
  tools: Array<string>;
  updated_at?: string | null;
}

export interface AnalyzeIn {
  code: string;
}

export interface ApprovalDecisionIn {
  decision: string;
  note?: string | null;
}

export interface ApprovalOut {
  id: string;
  action: string;
  resource: string | null;
  risk_level: RiskLevel;
  status: ApprovalStatus;
  requested_by: string;
  decided_by?: string | null;
  decision_note?: string | null;
  context: Record<string, unknown>;
  created_at: string;
  expires_at: string;
  decided_at?: string | null;
}

export type ApprovalStatus = "pending" | "approved" | "rejected" | "expired" | "consumed";

export interface ApproveIn {
  approval_id: string;
  note?: string | null;
}

export interface ArtifactCreate {
  kind: ArtifactKind;
  name: string;
  content: string;
  language?: string | null;
}

export type ArtifactKind = "note" | "design" | "code" | "tests" | "report" | "data";

export interface ArtifactOut {
  id: string;
  idea_id: string;
  kind: ArtifactKind;
  name: string;
  language: string | null;
  size: number;
  sha256: string;
  object_id: string | null;
  created_by: string;
  created_at: string;
}

export interface AuditEventOut {
  id: string;
  seq: number;
  ts: string;
  actor_id: string | null;
  action: string;
  resource_type: string | null;
  resource_id: string | null;
  outcome: string;
  details: Record<string, unknown>;
  request_id: string | null;
  prev_hash: string;
  hash: string;
}

export interface AuditVerifyOut {
  valid: boolean;
  checked: number;
  first_broken_seq?: number | null;
  head_hash: string;
}

export type Availability = "available" | "simulation" | "unverified" | "not_configured" | "unavailable";

export interface BackupCreateIn {
  label?: string;
  kind?: BackupKind;
  encrypt?: boolean;
}

export type BackupKind = "sqlite" | "postgres";

export interface BackupOut {
  id: string;
  label: string;
  kind: BackupKind;
  status: BackupStatus;
  encrypted: boolean;
  size_bytes?: number | null;
  sha256?: string | null;
  table_counts?: Record<string, number>;
  availability?: Availability;
  error?: string | null;
  created_by?: string | null;
  created_at: string;
  verified_at?: string | null;
}

export type BackupStatus = "running" | "completed" | "failed" | "verified" | "deleted";

export interface BackupVerifyOut {
  backup_id: string;
  ok: boolean;
  expected_counts: Record<string, number>;
  restored_counts: Record<string, number>;
  mismatches?: Record<string, [number, number]>;
  detail?: string;
}

export interface BaselineCreate {
  run_id: string;
  label: string;
}

export interface BaselineOut {
  id: string;
  label: string;
  run_id: string;
  scores: Array<SuiteScore>;
  simulated: boolean;
  created_by: string;
  created_at: string;
}

export interface BudgetCheckIn {
  tokens?: number;
  cost_usd?: number;
  seconds?: number;
  task_id?: string | null;
  conversation_id?: string | null;
}

export interface BudgetCheckOut {
  allowed: boolean;
  warnings: Array<string>;
  violated_budget_ids: Array<string>;
  remaining_tokens?: number | null;
  remaining_cost_usd?: number | null;
}

export interface BudgetCreate {
  scope?: BudgetScope;
  scope_id?: string | null;
  period?: BudgetPeriod;
  max_tokens?: number | null;
  max_cost_usd?: number | null;
  max_seconds?: number | null;
  hard_limit?: boolean;
}

export interface BudgetEnvelope {
  max_tokens?: number | null;
  max_cost_usd?: number | null;
  max_seconds?: number | null;
  used_tokens?: number;
  used_cost_usd?: number;
}

export interface BudgetOut {
  id: string;
  scope: BudgetScope;
  scope_id: string | null;
  period: BudgetPeriod;
  max_tokens: number | null;
  max_cost_usd: number | null;
  max_seconds: number | null;
  hard_limit: boolean;
  used_tokens: number;
  used_cost_usd: number;
  used_seconds: number;
  window_start: string;
  enabled: boolean;
}

export type BudgetPeriod = "day" | "month" | "lifetime";

export type BudgetScope = "tenant" | "user" | "task" | "conversation";

export interface BudgetUpdate {
  max_tokens?: number | null;
  max_cost_usd?: number | null;
  max_seconds?: number | null;
  hard_limit?: boolean | null;
  enabled?: boolean | null;
}

export type Cadence = "manual" | "interval" | "daily" | "weekly" | "monthly";

export interface CalibrationOut {
  n: number;
  ece: number | null;
  brier: number | null;
  bins: Array<ReliabilityBin>;
  min_samples: number;
  sources: Record<string, number>;
  note: string;
}

export interface CandidateIn {
  content: string;
  source_type: string;
  source_ref?: string | null;
  license?: string | null;
  reliability?: number | null;
  published_date?: string | null;
  topic?: string;
}

export type CandidateKind = "prompt" | "config" | "routing" | "code";

export interface CandidateOut {
  id: string;
  status: CandidateStatus;
  reasons: Array<string>;
  scores: ScoreBreakdown;
  retention: RetentionStatus;
  retention_until: string | null;
  conflicts_with: Array<string>;
  memory_record_id?: string | null;
  scan_verdict: string;
  source_type: string;
  source_ref: string | null;
  license: string | null;
  content_sha256: string;
  created_by: string;
  created_at: string;
}

export type CandidateStatus = "accepted" | "rejected" | "needs_review" | "superseded";

export interface CapabilityAssessment {
  area: string;
  evidence_count: number;
  accuracy: number | null;
  avg_confidence: number | null;
  calibration_gap: number | null;
  source: string;
}

export interface ChannelPref {
  in_app?: boolean;
  webhook?: boolean;
}

export interface ChatStopIn {
  conversation_id?: string | null;
  message_id?: string | null;
}

export interface ChatStopOut {
  stopped: boolean;
}

export interface ChatStreamIn {
  conversation_id?: string | null;
  message: string;
  model_id?: string | null;
  attachments?: Array<string>;
  temperature?: number | null;
  max_tokens?: number | null;
}

export type CheckerKind = "exact" | "numeric" | "regex" | "contains" | "unit_tests" | "set_match" | "tool_trace";

export interface ChunkOut {
  id: string;
  document_id: string;
  index: number;
  text: string;
  char_start: number;
  char_end: number;
  page?: number | null;
}

export interface Circuit {
  num_qubits: number;
  num_clbits?: number;
  ops: Array<GateOp>;
}

export interface CircuitCreate {
  name: string;
  circuit: Circuit;
  description?: string;
}

export type CircuitState = "closed" | "open" | "half_open";

export interface Citation {
  document_id: string;
  chunk_id: string;
  title: string;
  chunk_index: number;
  page?: number | null;
  source_url?: string | null;
  license?: string | null;
  publication_date?: string | null;
  collected_at?: string | null;
  reliability?: number | null;
}

export interface CitationCheckOut {
  ok: boolean;
  checked: number;
  unknown_citations: Array<string>;
  detail?: string;
}

export interface CitationCreate {
  citing_paper_id: string;
  cited_paper_id: string;
  context?: string | null;
}

export interface CitationOut {
  id: string;
  project_id: string;
  citing_paper_id: string;
  cited_paper_id: string;
  context: string | null;
  created_at: string;
}

export type CollabMode = "suggest" | "research_review" | "collaborate" | "execute_low_risk" | "propose_high_impact";

export interface CollabSettingsIn {
  default_mode?: CollabMode | null;
  per_domain?: Record<string, CollabMode> | null;
}

export interface CollabSettingsOut {
  default_mode: CollabMode;
  per_domain?: Record<string, CollabMode>;
}

export interface CollaborationRules {
  may_delegate_to?: Array<string>;
  may_receive_from?: Array<string>;
  max_delegation_depth?: number;
  requires_review_on_conflict?: boolean;
}

export interface CollaborationRulesOut {
  rules: Record<string, CollaborationRules>;
  delegation_edges: Array<[string, string]>;
  cycles: Array<Array<string>>;
}

export interface CommandIn {
  action: string;
  params?: Record<string, unknown>;
  approval_id?: string | null;
}

export interface CommandOut {
  id: string;
  device_id: string;
  action: string;
  params: Record<string, unknown>;
  risk_level?: RiskLevel;
  status: CommandStatus;
  approval_id: string | null;
  simulated: boolean;
  result: Record<string, unknown> | null;
  error: string | null;
  issued_by: string;
  created_at: string;
}

export type CommandStatus = "pending_approval" | "rejected" | "executed" | "failed" | "unavailable";

export interface CompareModelsIn {
  other_id: string;
}

export interface CompareModelsOut {
  a: string;
  b: string;
  metrics_a: Record<string, unknown>;
  metrics_b: Record<string, unknown>;
  deltas: Record<string, number | null>;
  comparable: boolean;
  notes: Array<string>;
}

export interface CompareOut {
  rows: Array<CompareRow>;
  notes?: Array<string>;
}

export interface CompareRow {
  metric: string;
  values: Record<string, number | null>;
  best?: string | null;
}

export interface ComparisonOut {
  paper_ids: Array<string>;
  rows: Array<ComparisonRow>;
  shared_terms: Array<string>;
  notes: Array<string>;
}

export interface ComparisonRow {
  field: string;
  values: Record<string, unknown>;
  agree?: boolean | null;
}

export interface CompleteIn {
  conclusion: string;
  limitations: string;
  based_on_run_ids: Array<string>;
}

export interface ComputeLimits {
  max_concurrent_tasks?: number;
  max_cpu_percent?: number;
  max_ram_percent?: number;
  cloud_enabled?: boolean;
  cloud_requires_approval?: boolean;
}

export interface ComputeLimitsUpdate {
  max_concurrent_tasks?: number | null;
  max_cpu_percent?: number | null;
  max_ram_percent?: number | null;
  cloud_enabled?: boolean | null;
  cloud_requires_approval?: boolean | null;
}

export interface ComputeStatusOut {
  cpu_percent: number;
  ram_percent: number;
  ram_available_mb: number;
  load_avg_1m: number | null;
  active_leases: number;
  queued: number;
  cloud_enabled: boolean;
  sampled_at: string;
}

export type ConfigTarget = "agent_prompt" | "routing_policy" | "gateway_defaults";

export interface ConfigVersionOut {
  target: ConfigTarget;
  target_key: string;
  version: number;
  value: Record<string, unknown>;
  release_id: string | null;
  active: boolean;
  created_at: string;
}

export interface ConflictOut {
  id: string;
  run_id: string;
  topic: string;
  agents: Array<string>;
  outputs: Array<Record<string, unknown>>;
  status: ConflictStatus;
  resolution?: string | null;
  review_item_id?: string | null;
  created_at: string;
}

export interface ConflictResolveIn {
  resolution: string;
  chosen_agent?: string | null;
}

export type ConflictStatus = "open" | "resolved" | "escalated";

export type ConsolidationKind = "consolidate" | "dedupe" | "contradictions" | "freshness" | "poison_review" | "all";

export interface ContradictionOut {
  id: string;
  record_a: string;
  record_b: string;
  reason: string;
  evidence: Array<Record<string, unknown>>;
  status: string;
  resolution?: string | null;
  created_at: string;
}

export interface ContradictionResolveIn {
  status: string;
  resolution: string;
  keep_record_id?: string | null;
}

export interface ConversationCreate {
  title?: string | null;
  model_id?: string | null;
  system_prompt?: string | null;
}

export interface ConversationOut {
  id: string;
  title: string;
  model_id: string | null;
  system_prompt: string | null;
  pinned: boolean;
  archived: boolean;
  message_count: number;
  last_message_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface ConversationUpdate {
  title?: string | null;
  pinned?: boolean | null;
  archived?: boolean | null;
  model_id?: string | null;
  system_prompt?: string | null;
}

export interface CrossCheckIn {
  circuit: Circuit;
  shots?: number;
  seed?: number;
  tolerance?: number;
}

export interface CrossCheckOut {
  numpy_probabilities: Record<string, number>;
  qiskit_probabilities: Record<string, number> | null;
  max_abs_diff: number | null;
  agree: boolean | null;
  qiskit_available: boolean;
  detail?: string;
}

export interface DatasetItem {
  id: string;
  text: string;
  split?: string | null;
  label?: string | null;
}

export interface DatasetVersionCreate {
  content_ref: string;
  sha256?: string | null;
  row_count?: number | null;
  notes?: string;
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

export type Decision = "allow" | "require_approval" | "deny";

export interface DecisionOut {
  decision: Decision;
  risk_level: RiskLevel;
  matched_policy_id?: string | null;
  reasons: Array<string>;
  approval_id?: string | null;
}

export interface DelegationEdge {
  id: string;
  run_id: string;
  from_agent: string;
  to_agent: string;
  depth: number;
  message_id?: string | null;
  status: string;
}

export interface DelegationGraphOut {
  run_id: string;
  nodes: Array<string>;
  edges: Array<DelegationEdge>;
  cycles_rejected: number;
}

export interface DeploymentEventOut {
  id: string;
  release_id: string;
  event: string;
  detail: Record<string, unknown>;
  actor_id: string | null;
  created_at: string;
}

export interface DeviceCreate {
  name: string;
  adapter: string;
  profile_id?: string | null;
  connection?: Record<string, unknown>;
}

export interface DeviceOut {
  id: string;
  name: string;
  adapter: string;
  profile_id: string | null;
  kind: AdapterKind;
  availability: Availability;
  simulated: boolean;
  state: Record<string, unknown>;
  created_at: string;
}

export interface DiscoveryCreate {
  domain: string;
  question: string;
  review_gates?: Array<DiscoveryStage>;
  source_names?: Array<string>;
  max_papers?: number;
  simulation_scenario_id?: string | null;
  experiment_executor?: string | null;
}

export type DiscoveryStage = "domain" | "question" | "literature" | "findings" | "gaps" | "hypotheses" | "design" | "execute" | "evaluate" | "baseline" | "report" | "store" | "follow_up";

export type DiscoveryStatus = "queued" | "running" | "waiting_review" | "concluded_with_evidence" | "concluded_inconclusive" | "failed" | "cancelled";

export type DocClass = "scientific" | "code" | "business" | "legal" | "general" | "unknown";

export interface DocHitOut {
  chunk: ChunkOut;
  score: number;
  citation: Citation;
  untrusted?: boolean;
  embedding_model: string;
}

export interface DocIngestIn {
  title: string;
  upload_id?: string | null;
  text?: string | null;
  collection?: string;
  source?: DocSourceMeta;
  chunk_chars?: number;
  chunk_overlap?: number;
}

export interface DocSearchIn {
  query: string;
  k?: number;
  collection?: string | null;
  rerank?: boolean;
}

export interface DocSourceMeta {
  source_url?: string | null;
  license?: string | null;
  collected_at?: string | null;
  publication_date?: string | null;
  reliability?: number | null;
  authors?: Array<string>;
}

export type DocStatus = "queued" | "processing" | "stored" | "duplicate" | "rejected" | "failed";

export interface DocumentOut {
  id: string;
  title: string;
  collection: string;
  status: DocStatus;
  content_type: string;
  doc_class: DocClass;
  sha256: string;
  chunk_count: number;
  char_count: number;
  source: Record<string, unknown>;
  duplicate_of?: string | null;
  reject_reason?: string | null;
  embedding_model?: string | null;
  embedding_neural?: boolean | null;
  task_id?: string | null;
  created_by: string;
  created_at: string;
  updated_at: string;
}

export interface DomainParam {
  name: string;
  type: string;
  default?: unknown;
  min?: number | null;
  max?: number | null;
  unit?: string | null;
  description?: string;
}

export interface DownloadPlanCreate {
  repo_id: string;
  revision?: string;
  purpose?: string;
}

export interface DownloadPlanOut {
  id: string;
  repo_id: string;
  revision: string;
  status: string;
  estimated_size_bytes?: number | null;
  files?: Array<string>;
  licence_warnings?: Array<string>;
  approval_id?: string | null;
  created_at: string;
}

export interface DuplicateDecisionIn {
  action: string;
  keep_record_id?: string | null;
}

export interface DuplicateGroupOut {
  id: string;
  record_ids: Array<string>;
  similarity: number;
  method: string;
  status: string;
  created_at: string;
}

export interface EmbedIn {
  texts: Array<string>;
  provider?: string | null;
  include_vectors?: boolean;
}

export interface EmbedOut {
  provider: string;
  model: string;
  dim: number;
  version: string;
  neural: boolean;
  count: number;
  vectors?: Array<Array<number>> | null;
}

export type EmbeddingKind = "openai_compatible" | "local_hash" | "sentence_transformers";

export interface EmbeddingProviderOut {
  name: string;
  kind: EmbeddingKind;
  model: string;
  dim: number | null;
  version: string;
  availability: Availability;
  neural: boolean;
  detail?: string;
}

export interface EntityCreate {
  name: string;
  type?: string;
  description?: string;
  aliases?: Array<string>;
  evidence?: Array<EvidenceRef>;
  properties?: Record<string, unknown>;
}

export interface EntityOut {
  id: string;
  name: string;
  type: string;
  description: string;
  aliases: Array<string>;
  status: EntityStatus;
  evidence: Array<EvidenceRef>;
  properties: Record<string, unknown>;
  extraction_method: string;
  confidence?: number | null;
  created_by?: string | null;
  created_at: string;
}

export type EntityStatus = "asserted" | "extracted" | "reviewed" | "disputed";

export interface EntityUpdate {
  description?: string | null;
  aliases?: Array<string> | null;
  status?: EntityStatus | null;
  properties?: Record<string, unknown> | null;
}

export interface EvalItemOut {
  id: string;
  run_id: string;
  suite_key: string;
  item_id: string;
  verdict: ItemVerdict;
  expected?: unknown;
  actual?: string | null;
  detail?: string;
  latency_ms?: number | null;
  tokens?: number | null;
}

export interface EvalRunCreate {
  suite_keys: Array<string>;
  model_id?: string | null;
  agent_key?: string | null;
  limit_items?: number | null;
  seed?: number;
  label?: string;
  timeout_per_item_seconds?: number;
}

export interface EvalRunOut {
  id: string;
  label: string;
  state: eval_bench_RunState;
  task_id: string | null;
  model_label: string | null;
  simulated: boolean;
  scores: Array<SuiteScore>;
  overall: number | null;
  seed: number;
  created_by: string;
  created_at: string;
  finished_at?: string | null;
  error?: string | null;
}

export interface EvaluateIn {
  action: string;
  resource?: string | null;
  context?: Record<string, unknown>;
}

export interface EvidenceLink {
  kind: string;
  ref: string;
  description?: string;
}

export interface EvidenceOut {
  proposal_id: string;
  observations: Array<ObservationOut>;
  baseline: Record<string, unknown> | null;
  candidate: Record<string, unknown> | null;
  comparison: Record<string, unknown> | null;
  security_review: Record<string, unknown> | null;
  sandbox: Record<string, unknown> | null;
  stage_history: Array<Record<string, unknown>>;
}

export interface EvidenceRef {
  source_type: string;
  source_id: string;
  quote?: string | null;
}

export interface ExperimentCreate {
  title: string;
  question: string;
  hypothesis: string;
  references?: Array<string>;
  baseline?: string;
  config?: Record<string, unknown>;
  dataset_version_id?: string | null;
  metrics?: Array<string>;
  executor?: string;
  project_id?: string | null;
}

export interface ExperimentIn {
  suite_keys: Array<string>;
  limit_items?: number | null;
}

export interface ExperimentOut {
  id: string;
  title: string;
  question: string;
  hypothesis: string;
  references: Array<string>;
  baseline: string;
  config: Record<string, unknown>;
  dataset_version_id: string | null;
  metrics: Array<string>;
  executor: string;
  project_id: string | null;
  status: ExperimentStatus;
  limitations: string;
  conclusion: string | null;
  run_count?: number;
  reproducible?: boolean | null;
  created_by: string;
  created_at: string;
  completed_at?: string | null;
}

export type ExperimentStatus = "draft" | "running" | "completed" | "failed" | "cancelled";

export interface ExperimentUpdate {
  title?: string | null;
  question?: string | null;
  hypothesis?: string | null;
  references?: Array<string> | null;
  baseline?: string | null;
  config?: Record<string, unknown> | null;
  metrics?: Array<string> | null;
  limitations?: string | null;
}

export interface ExpertInputIn {
  content: string;
  domain: string;
  credentials_note?: string | null;
  references?: Array<string>;
}

export interface ExpertInputOut {
  id: string;
  memory_record_id: string | null;
  label?: string;
  verification: string;
  domain: string;
  status: string;
  created_at: string;
}

export interface ExtractIn {
  source_type: string;
  source_ids?: Array<string>;
  text?: string | null;
  mode?: string;
}

export interface ExtractOut {
  mode_used: string;
  entities_created: number;
  relationships_created: number;
  skipped: number;
  warnings?: Array<string>;
}

export interface FailurePolicy {
  max_retries?: number;
  backoff_seconds?: number;
  pause_after_consecutive_failures?: number;
}

export interface Finding {
  rule: string;
  severity: RiskLevel;
  excerpt: string;
  offset?: number | null;
}

export interface FindingOut {
  id: string;
  discovery_id: string;
  statement: string;
  kind: string;
  verification: string;
  evidence: Array<Record<string, unknown>>;
  created_at: string;
}

export interface FindingRecordOut {
  id: string;
  source: string;
  verdict: ScanVerdict;
  rules: Array<string>;
  severity: RiskLevel;
  resource_ref?: string | null;
  created_at: string;
}

export interface ForgotPasswordIn {
  email: string;
}

export interface GateDecisionIn {
  decision: string;
  note?: string | null;
}

export interface GateIn {
  candidate_run_id: string;
  baseline_id: string;
  max_regression?: number;
  require_same_versions?: boolean;
}

export interface GateOp {
  gate: string;
  targets: Array<number>;
  params?: Array<number>;
  clbit?: number | null;
}

export interface GateOut {
  passed: boolean;
  verdict: "pass" | "fail" | "inconclusive";
  deltas: Array<SuiteDelta>;
  reasons: Array<string>;
}

export interface GpuDevice {
  index: number;
  name: string;
  memory_total_mb?: number | null;
  memory_used_mb?: number | null;
  utilization_percent?: number | null;
  source: string;
}

export interface GpuInfo {
  vendor: string;
  name: string;
  memory_mb?: number | null;
  backend: string;
}

export interface GpuMetricsOut {
  availability: Availability;
  devices?: Array<GpuDevice>;
  detail?: string;
}

export interface GraphBackendOut {
  name: string;
  availability: Availability;
  detail: string;
}

export interface GraphExportOut {
  nodes: Array<Record<string, unknown>>;
  links: Array<Record<string, unknown>>;
  truncated: boolean;
  counts: Record<string, number>;
}

export interface GraphStatsOut {
  entities: number;
  relationships: number;
  by_type: Record<string, number>;
  by_status: Record<string, number>;
}

export interface GuaranteeReport {
  scrubbed_env: boolean;
  temp_workspace: boolean;
  cpu_time_limit: boolean;
  memory_limit: boolean;
  wall_timeout: boolean;
  network_disabled: boolean;
  filesystem_isolated: boolean;
  process_isolated: boolean;
  notes?: Array<string>;
}

export interface HFEndpointCheckIn {
  base_url: string;
  model: string;
}

export interface HFEndpointCheckOut {
  availability: Availability;
  detail: string;
  latency_ms?: number | null;
}

export interface HFModelOut {
  repo_id: string;
  pipeline_tag?: string | null;
  license?: string | null;
  size_bytes?: number | null;
  downloads?: number | null;
  likes?: number | null;
  gated?: boolean;
  tags?: Array<string>;
  last_modified?: string | null;
  licence_warnings?: Array<string>;
  source_url: string;
}

export interface HFStatusOut {
  token_configured: boolean;
  availability: Availability;
  hub_url: string;
  live_verified?: boolean;
  detail?: string;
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
  gpus: Array<GpuInfo>;
  accelerator: string;
  detected_at: string;
}

export interface HealthCheck {
  name: string;
  status: "ok" | "degraded" | "down" | "unconfigured";
  detail?: string;
  latency_ms?: number | null;
}

export interface HypothesisCreate {
  statement: string;
  origin?: HypothesisOrigin;
  rationale?: string;
  source_paper_id?: string | null;
  generated_by_agent?: string | null;
}

export type HypothesisOrigin = "published" | "aurora_generated" | "user";

export interface HypothesisOut {
  id: string;
  project_id: string;
  statement: string;
  origin: HypothesisOrigin;
  status: VerificationStatus;
  rationale: string;
  source_paper_id: string | null;
  generated_by_agent: string | null;
  evidence: Array<EvidenceLink>;
  status_history: Array<Record<string, unknown>>;
  reviewed_by?: string | null;
  created_by: string;
  created_at: string;
  updated_at: string;
}

export interface HypothesisStatusIn {
  status: VerificationStatus;
  note?: string;
  evidence?: Array<EvidenceLink>;
}

export interface IdeaCreate {
  title: string;
  description: string;
  domain?: string;
  generated_by_agent?: string | null;
}

export interface IdeaOut {
  id: string;
  title: string;
  description: string;
  domain: string;
  stage: IdeaStage;
  generated_by_agent: string | null;
  artifact_count?: number;
  sandbox_run_ids?: Array<string>;
  last_test_passed?: boolean | null;
  evaluation?: Record<string, unknown> | null;
  reviewed_by?: string | null;
  release_record_id?: string | null;
  created_by: string;
  created_at: string;
  updated_at: string;
}

export type IdeaStage = "idea" | "feasibility" | "research" | "design" | "prototype" | "testing" | "evaluation" | "human_review" | "approved_release" | "rejected" | "archived";

export interface InstantiateIn {
  key: string;
  name?: string | null;
}

export interface IntegrationOut {
  key: string;
  name: string;
  category: string;
  status: IntegrationStatus;
  detail: string;
  capabilities: Array<string>;
  last_checked_at: string | null;
  testable: boolean;
}

export type IntegrationStatus = "connected" | "degraded" | "error" | "not_configured" | "unavailable" | "planned";

export interface IntegrationTestOut {
  key: string;
  ok: boolean;
  status: IntegrationStatus;
  detail: string;
  latency_ms?: number | null;
  tested_at: string;
}

export interface IntelligenceModuleOut {
  name: string;
  version: string;
  maturity: Maturity;
  state: "registered" | "ready" | "failed" | "stopped";
  health?: "ok" | "degraded" | "down" | "planned" | null;
  health_detail?: string;
  error?: string | null;
  required_permission?: string | null;
  executions?: number;
  failures?: number;
}

export interface InvokeIn {
  input: string;
  context?: Record<string, unknown>;
  run_id?: string | null;
  model_id?: string | null;
}

export interface InvokeOut {
  agent_key: string;
  run_id: string;
  status: string;
  output: Record<string, unknown>;
  tool_calls: number;
  simulated: boolean;
  provider_label?: string | null;
  error?: string | null;
}

export type IsolationLevel = "best_effort" | "strict";

export type ItemVerdict = "passed" | "failed" | "error" | "skipped";

export interface JobBudget {
  max_cost_usd_per_run?: number | null;
  max_tokens_per_run?: number | null;
  max_runs_per_day?: number | null;
}

export interface JobRunOut {
  id: string;
  job_id: string;
  job_name: string;
  status: learning_sched_RunStatus;
  task_id: string | null;
  attempt: number;
  scheduled_for: string;
  started_at: string | null;
  finished_at: string | null;
  cost_usd?: number | null;
  result?: Record<string, unknown> | null;
  error?: string | null;
}

export type JobState = "queued" | "running" | "succeeded" | "failed" | "cancelled";

export type JobStatus = "active" | "paused" | "disabled";

export interface JobUpdate {
  name?: string | null;
  cadence?: Cadence | null;
  interval_minutes?: number | null;
  hour_utc?: number | null;
  weekday?: number | null;
  day_of_month?: number | null;
  params?: Record<string, unknown> | null;
  failure_policy?: FailurePolicy | null;
  budget?: JobBudget | null;
}

export interface KnowledgeLimitIn {
  query: string;
}

export interface KnowledgeLimitOut {
  query: string;
  memory_hits: number;
  document_hits: number;
  best_score: number | null;
  top_sources: Array<Record<string, unknown>>;
  verdict: string;
  gaps: Array<string>;
  explanation: string;
}

export interface LeakageFinding {
  kind: string;
  item_a: string;
  item_b?: string | null;
  splits: Array<string>;
  similarity?: number | null;
}

export interface LeakageIn {
  items: Array<DatasetItem>;
  eval_reference_ids?: Array<string>;
  near_dup_threshold?: number;
}

export interface LeakageReport {
  ok: boolean;
  counts: Record<string, number>;
  findings: Array<LeakageFinding>;
  method: string;
}

export interface LearningReportCreate {
  period: Period;
  anchor_date?: string | null;
}

export interface LearningReportListItem {
  id: string;
  period: Period;
  period_start: string;
  period_end: string;
  empty: boolean;
  created_at: string;
}

export interface LearningReportOut {
  id: string;
  period: Period;
  period_start: string;
  period_end: string;
  empty: boolean;
  summary: string;
  metrics: MetricBlock;
  sections: Array<Record<string, unknown>>;
  created_by: string | null;
  created_at: string;
}

export interface LiveOut {
  status?: "ok";
}

export interface LockoutOut {
  id: string;
  email: string | null;
  ip: string | null;
  failures: number;
  locked_until: string | null;
  last_failure_at: string | null;
}

export interface LoginIn {
  email: string;
  password: string;
  mfa_code?: string | null;
}

export type Maturity = "implemented" | "partial" | "simulated" | "planned" | "research";

export interface MeOut {
  user: UserOut;
  tenant: TenantOut;
  permissions: Array<string>;
  expires_at: string;
  csrf_token: string;
}

export interface MemoryCreate {
  content: string;
  kind?: RecordKind;
  source: SourceRef;
  verification?: Verification;
  retention?: RetentionPolicy;
  ttl_days?: number | null;
  tags?: Array<string>;
  metadata?: Record<string, unknown>;
  shared?: boolean;
}

export interface MemoryRecordOut {
  id: string;
  content: string;
  kind: RecordKind;
  source: SourceRef;
  verification: Verification;
  status: RecordStatus;
  quarantine_reason?: string | null;
  trust_score: number;
  retention: RetentionPolicy;
  expires_at: string | null;
  tags: Array<string>;
  metadata: Record<string, unknown>;
  shared: boolean;
  created_by: string;
  created_at: string;
  updated_at: string;
}

export interface MemoryStats {
  total: number;
  by_kind: Record<string, number>;
  by_verification: Record<string, number>;
  quarantined: number;
  expired_pending_purge: number;
  embedding_model?: string;
}

export interface MemoryUpdate {
  content?: string | null;
  tags?: Array<string> | null;
  retention?: RetentionPolicy | null;
  ttl_days?: number | null;
  shared?: boolean | null;
}

export interface MessageOut {
  id: string;
  conversation_id: string;
  role: MessageRole;
  content: string;
  status: MessageStatus;
  model_name?: string | null;
  provider_kind?: string | null;
  simulated?: boolean;
  prompt_tokens?: number | null;
  completion_tokens?: number | null;
  parent_id?: string | null;
  attachments?: Array<string>;
  feedback?: "up" | "down" | null;
  created_at: string;
}

export type MessageRole = "system" | "user" | "assistant" | "tool";

export type MessageStatus = "complete" | "streaming" | "stopped" | "error";

export type MessageType = "task" | "result" | "error" | "query" | "delegate" | "review_request" | "conflict" | "control";

export interface MetricBlock {
  jobs_run: number;
  jobs_failed: number;
  sources_processed: number;
  records_created: number;
  records_rejected: number;
  top_reject_reasons: Array<Record<string, unknown>>;
  evaluations_run: number;
  latest_scores: Array<Record<string, unknown>>;
  cost_usd: number;
  tokens: number;
  simulated_requests: number;
}

export interface MfaDisableIn {
  password: string;
  code: string;
}

export interface MfaEnrollOut {
  secret: string;
  otpauth_uri: string;
  issuer?: string;
}

export interface MfaStatusOut {
  enabled: boolean;
  recovery_codes_remaining: number;
  enrolled_at?: string | null;
}

export interface MfaVerifyIn {
  code: string;
}

export interface MfaVerifyOut {
  enabled: boolean;
  recovery_codes: Array<string>;
}

export interface ModeOut {
  mode: CollabMode;
  label: string;
  description: string;
  ai_may_execute: boolean;
  approval_required: boolean;
  max_risk_for_auto?: RiskLevel | null;
}

export interface ModelCreate {
  provider_id: string;
  name: string;
  display_name?: string | null;
  capabilities?: Array<string>;
  context_window?: number | null;
  input_cost_per_1k?: number;
  output_cost_per_1k?: number;
}

export interface ModelOut {
  id: string;
  provider_id: string;
  provider_name: string;
  name: string;
  display_name: string;
  capabilities: Array<string>;
  context_window: number | null;
  input_cost_per_1k: number;
  output_cost_per_1k: number;
  enabled: boolean;
  simulated: boolean;
  source: "discovered" | "manual" | "builtin";
  health: ProviderStatus;
  discovered_at?: string | null;
}

export type ModelStage = "candidate" | "validated" | "active" | "retired";

export interface ModelUpdate {
  display_name?: string | null;
  enabled?: boolean | null;
  capabilities?: Array<string> | null;
  context_window?: number | null;
  input_cost_per_1k?: number | null;
  output_cost_per_1k?: number | null;
}

export interface ModelVersionOut {
  id: string;
  name: string;
  version: number;
  trainer: string;
  job_id: string;
  stage: ModelStage;
  metrics: Record<string, unknown>;
  regression: Record<string, unknown> | null;
  object_id: string | null;
  sha256: string;
  created_at: string;
}

export interface ModuleHealthOut {
  name: string;
  status: "loaded" | "skipped" | "error";
  detail?: string;
}

export interface ModuleStatusOut {
  name: string;
  label: string;
  phase: number;
  maturity: Maturity;
  status: "active" | "degraded" | "planned" | "research" | "error" | "skipped";
  detail?: string;
}

export interface MonitorOut {
  release_id: string;
  baseline_metrics: Record<string, number | null>;
  current_metrics: Record<string, number | null>;
  samples: number;
  regression_detected: boolean | null;
  thresholds: Record<string, number>;
  recommendation: string;
}

export type Namespace = "uploads" | "documents" | "artifacts" | "checkpoints" | "reports" | "backups" | "misc";

export interface NeighbourhoodOut {
  center: EntityOut;
  depth: number;
  nodes: Array<EntityOut>;
  edges: Array<RelationshipOut>;
  truncated?: boolean;
}

export interface NoteCreate {
  body: string;
  paper_id?: string | null;
  hypothesis_id?: string | null;
}

export interface NoteOut {
  id: string;
  project_id: string;
  paper_id: string | null;
  hypothesis_id: string | null;
  body: string;
  created_by: string;
  created_at: string;
  updated_at: string;
}

export interface NoteUpdate {
  body: string;
}

export type NotificationKind = "approval_requested" | "approval_decided" | "task_failed" | "security_finding" | "learning_report" | "evolution_proposal" | "review_requested" | "backup" | "system" | "password_reset";

export interface NotificationOut {
  id: string;
  kind: NotificationKind;
  severity: Severity;
  title: string;
  body?: string;
  link?: string | null;
  source_module?: string | null;
  source_ref?: string | null;
  read_at?: string | null;
  created_at: string;
}

export interface ObservationOut {
  id: string;
  source: ObservationSource;
  ref_module: string;
  ref_id: string;
  summary: string;
  severity: string;
  proposal_id?: string | null;
  created_at: string;
}

export type ObservationSource = "failed_task" | "tool_failure" | "low_eval_score" | "agent_failure" | "human_feedback";

export interface Ok {
  ok?: boolean;
}

export interface OtelStatus {
  sdk_installed: boolean;
  enabled: boolean;
  exporter: string;
  endpoint_configured: boolean;
  spans_started?: number;
}

export interface OverviewState {
}

export interface Page_AgentMessageOut_ {
  items: Array<AgentMessageOut>;
  next_cursor?: string | null;
}

export interface Page_AgentOut_ {
  items: Array<AgentOut>;
  next_cursor?: string | null;
}

export interface Page_AgentRunOut_ {
  items: Array<AgentRunOut>;
  next_cursor?: string | null;
}

export interface Page_ApprovalOut_ {
  items: Array<ApprovalOut>;
  next_cursor?: string | null;
}

export interface Page_AuditEventOut_ {
  items: Array<AuditEventOut>;
  next_cursor?: string | null;
}

export interface Page_BackupOut_ {
  items: Array<BackupOut>;
  next_cursor?: string | null;
}

export interface Page_CandidateOut_ {
  items: Array<CandidateOut>;
  next_cursor?: string | null;
}

export interface Page_ChunkOut_ {
  items: Array<ChunkOut>;
  next_cursor?: string | null;
}

export interface Page_CircuitOut_ {
  items: Array<quantum_CircuitOut>;
  next_cursor?: string | null;
}

export interface Page_CommandOut_ {
  items: Array<CommandOut>;
  next_cursor?: string | null;
}

export interface Page_ConfigVersionOut_ {
  items: Array<ConfigVersionOut>;
  next_cursor?: string | null;
}

export interface Page_ContradictionOut_ {
  items: Array<ContradictionOut>;
  next_cursor?: string | null;
}

export interface Page_ConversationOut_ {
  items: Array<ConversationOut>;
  next_cursor?: string | null;
}

export interface Page_DatasetOut_ {
  items: Array<training_DatasetOut>;
  next_cursor?: string | null;
}

export interface Page_DiscoveryOut_ {
  items: Array<discovery_DiscoveryOut>;
  next_cursor?: string | null;
}

export interface Page_DocumentOut_ {
  items: Array<DocumentOut>;
  next_cursor?: string | null;
}

export interface Page_DownloadPlanOut_ {
  items: Array<DownloadPlanOut>;
  next_cursor?: string | null;
}

export interface Page_DuplicateGroupOut_ {
  items: Array<DuplicateGroupOut>;
  next_cursor?: string | null;
}

export interface Page_EntityOut_ {
  items: Array<EntityOut>;
  next_cursor?: string | null;
}

export interface Page_EvalItemOut_ {
  items: Array<EvalItemOut>;
  next_cursor?: string | null;
}

export interface Page_EvalRunOut_ {
  items: Array<EvalRunOut>;
  next_cursor?: string | null;
}

export interface Page_ExperimentOut_ {
  items: Array<ExperimentOut>;
  next_cursor?: string | null;
}

export interface Page_FeedbackOut_ {
  items: Array<collab_FeedbackOut>;
  next_cursor?: string | null;
}

export interface Page_FindingRecordOut_ {
  items: Array<FindingRecordOut>;
  next_cursor?: string | null;
}

export interface Page_IdeaOut_ {
  items: Array<IdeaOut>;
  next_cursor?: string | null;
}

export interface Page_JobOut_ {
  items: Array<training_JobOut>;
  next_cursor?: string | null;
}

export interface Page_JobRunOut_ {
  items: Array<JobRunOut>;
  next_cursor?: string | null;
}

export interface Page_LearningReportListItem_ {
  items: Array<LearningReportListItem>;
  next_cursor?: string | null;
}

export interface Page_MemoryRecordOut_ {
  items: Array<MemoryRecordOut>;
  next_cursor?: string | null;
}

export interface Page_MessageOut_ {
  items: Array<MessageOut>;
  next_cursor?: string | null;
}

export interface Page_ModelVersionOut_ {
  items: Array<ModelVersionOut>;
  next_cursor?: string | null;
}

export interface Page_NotificationOut_ {
  items: Array<NotificationOut>;
  next_cursor?: string | null;
}

export interface Page_ObservationOut_ {
  items: Array<ObservationOut>;
  next_cursor?: string | null;
}

export interface Page_PaperOut_ {
  items: Array<PaperOut>;
  next_cursor?: string | null;
}

export interface Page_PoisonReviewItemOut_ {
  items: Array<PoisonReviewItemOut>;
  next_cursor?: string | null;
}

export interface Page_ProjectOut_ {
  items: Array<ProjectOut>;
  next_cursor?: string | null;
}

export interface Page_QuantumJobOut_ {
  items: Array<QuantumJobOut>;
  next_cursor?: string | null;
}

export interface Page_RelationshipOut_ {
  items: Array<RelationshipOut>;
  next_cursor?: string | null;
}

export interface Page_ReleaseOut_ {
  items: Array<ReleaseOut>;
  next_cursor?: string | null;
}

export interface Page_ReportListItem_ {
  items: Array<ReportListItem>;
  next_cursor?: string | null;
}

export interface Page_ReviewItemOut_ {
  items: Array<ReviewItemOut>;
  next_cursor?: string | null;
}

export interface Page_RunOut_ {
  items: Array<consolidation_RunOut>;
  next_cursor?: string | null;
}

export interface Page_SandboxRunOut_ {
  items: Array<SandboxRunOut>;
  next_cursor?: string | null;
}

export interface Page_ScenarioOut_ {
  items: Array<ScenarioOut>;
  next_cursor?: string | null;
}

export interface Page_SearchHit_ {
  items: Array<SearchHit>;
  next_cursor?: string | null;
}

export interface Page_SimRunOut_ {
  items: Array<SimRunOut>;
  next_cursor?: string | null;
}

export interface Page_StorageObjectOut_ {
  items: Array<StorageObjectOut>;
  next_cursor?: string | null;
}

export interface Page_TaskOut_ {
  items: Array<TaskOut>;
  next_cursor?: string | null;
}

export interface Page_ToolExecutionOut_ {
  items: Array<ToolExecutionOut>;
  next_cursor?: string | null;
}

export interface Page_UploadOut_ {
  items: Array<UploadOut>;
  next_cursor?: string | null;
}

export interface Page_UserOut_ {
  items: Array<UserOut>;
  next_cursor?: string | null;
}

export interface Page_WorkflowOut_ {
  items: Array<WorkflowOut>;
  next_cursor?: string | null;
}

export interface PaperCreate {
  title: string;
  authors?: Array<string>;
  abstract?: string;
  published_date?: string | null;
  doi?: string | null;
  url?: string | null;
  venue?: string | null;
  license?: string | null;
  source?: SourceName | null;
  external_id?: string | null;
}

export interface PaperImportIn {
  items: Array<[SourceName, string]>;
}

export interface PaperOut {
  id: string;
  project_id: string;
  title: string;
  authors: Array<string>;
  abstract: string;
  published_date: string | null;
  doi: string | null;
  url: string | null;
  venue: string | null;
  license: string | null;
  source: SourceName | null;
  external_id: string | null;
  attribution?: string;
  verification?: VerificationStatus;
  retrieved_at?: string | null;
  added_by: string;
  created_at: string;
}

export interface PasswordChangeIn {
  current_password: string;
  new_password: string;
}

export interface PathOut {
  found: boolean;
  length?: number | null;
  nodes?: Array<EntityOut>;
  edges?: Array<RelationshipOut>;
}

export interface PauliTerm {
  coeff: number;
  paulis: string;
}

export type Period = "daily" | "weekly" | "monthly";

export interface PermissionOut {
  key: string;
  description: string;
}

export interface PgvectorSpecOut {
  extension?: string;
  column_type: string;
  index_ddl: string;
  applied?: boolean;
  note: string;
}

export interface PlacementDecision {
  target: PlacementTarget;
  reason: string;
  requires_approval?: boolean;
  constraints?: Record<string, number | string | boolean>;
  cloud_available?: boolean;
}

export type PlacementTarget = "local" | "cloud" | "queue" | "deny";

export interface PoisonDecisionIn {
  action: string;
  note?: string | null;
}

export interface PoisonReviewItemOut {
  id: string;
  record_id: string;
  reasons: Array<string>;
  status: string;
  created_at: string;
}

export interface PolicyCreate {
  name: string;
  action_pattern: string;
  risk_level: RiskLevel;
  decision: Decision;
  description?: string;
}

export interface PolicyOut {
  id: string;
  name: string;
  action_pattern: string;
  risk_level: RiskLevel;
  decision: Decision;
  description?: string;
  enabled?: boolean;
  builtin?: boolean;
  updated_at: string;
}

export interface PolicyUpdate {
  risk_level?: RiskLevel | null;
  decision?: Decision | null;
  enabled?: boolean | null;
  description?: string | null;
}

export interface PreferencesIn {
  channels?: Record<string, ChannelPref>;
  min_severity?: Severity | null;
}

export interface PreferencesOut {
  channels: Record<string, ChannelPref>;
  min_severity?: Severity;
}

export interface ProfileCreate {
  name: string;
  adapter: string;
  limits?: Record<string, unknown>;
  description?: string;
}

export interface ProfileOut {
  id: string;
  name: string;
  adapter: string;
  limits: Record<string, unknown>;
  description: string;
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
  recent: Array<Record<string, unknown>>;
}

export interface ProjectCreate {
  title: string;
  objective: string;
  domain?: string;
  methodology?: string;
  tags?: Array<string>;
}

export interface ProjectOut {
  id: string;
  title: string;
  objective: string;
  domain: string;
  methodology: string;
  status: ProjectStatus;
  tags: Array<string>;
  paper_count?: number;
  hypothesis_count?: number;
  note_count?: number;
  created_by: string;
  created_at: string;
  updated_at: string;
}

export type ProjectStatus = "active" | "archived";

export interface ProjectUpdate {
  title?: string | null;
  objective?: string | null;
  domain?: string | null;
  methodology?: string | null;
  status?: ProjectStatus | null;
  tags?: Array<string> | null;
}

export interface ProposalDecisionIn {
  decision: string;
  note?: string | null;
  modified_payload?: Record<string, unknown> | null;
}

export type ProposalStatus = "suggested" | "in_review" | "approval_pending" | "approved" | "rejected" | "executed" | "expired" | "failed";

export interface PrototypeRunIn {
  code_artifact_id: string;
  tests_artifact_id?: string | null;
  isolation?: string;
  approval_id?: string | null;
}

export interface ProviderCapabilityOut {
  name: string;
  mode: string;
  availability: Availability;
  max_qubits: number | null;
  gates: Array<string>;
  credentials_configured?: boolean;
  detail?: string;
}

export interface ProviderCreate {
  name: string;
  kind: ProviderKind;
  base_url?: string | null;
  api_key?: string | null;
  default_model?: string | null;
  config?: Record<string, unknown>;
}

export type ProviderKind = "openai_compatible" | "anthropic" | "local_fallback";

export type ProviderStatus = "unconfigured" | "healthy" | "degraded" | "down";

export interface ProviderTestOut {
  ok: boolean;
  status: ProviderStatus;
  detail: string;
  latency_ms?: number | null;
  models_found?: number | null;
}

export interface ProviderUpdate {
  name?: string | null;
  base_url?: string | null;
  api_key?: string | null;
  default_model?: string | null;
  enabled?: boolean | null;
  config?: Record<string, unknown> | null;
}

export interface PutObjectIn {
  namespace?: Namespace;
  name: string;
  content_base64: string;
  content_type?: string;
}

export interface QuantumCapabilitiesOut {
  mode?: string;
  max_qubits?: number;
  gates: Array<string>;
  backends: Record<string, Availability>;
  statement?: string;
}

export interface QuantumJobCreate {
  circuit_id?: string | null;
  circuit?: Circuit | null;
  shots?: number;
  seed?: number;
  backend?: string;
  return_statevector?: boolean;
}

export interface QuantumJobOut {
  id: string;
  circuit_id: string | null;
  state: JobState;
  backend: string;
  shots: number;
  seed: number;
  result: QuantumResult | null;
  error?: string | null;
  task_id?: string | null;
  created_by: string;
  created_at: string;
  finished_at?: string | null;
}

export interface QuantumResult {
  mode?: string;
  simulated?: boolean;
  backend: string;
  num_qubits: number;
  shots: number;
  seed: number;
  probabilities: Record<string, number>;
  counts?: Record<string, number> | null;
  statevector?: Array<[number, number]> | null;
  measured_clbits?: Record<string, number> | null;
}

export interface ReadyOut {
  status: "ok" | "degraded" | "down";
  checks: Array<HealthCheck>;
  version: string;
  uptime_seconds: number;
  checked_at: string;
}

export interface RecognisedError {
  id: string;
  source: string;
  ref_id: string;
  category: string;
  description: string;
  occurred_at: string;
}

export type RecordKind = "fact" | "note" | "preference" | "episode" | "document_chunk";

export type RecordStatus = "active" | "quarantined" | "expired" | "deleted";

export interface RecordVersionOut {
  record_id: string;
  version: number;
  content_sha256: string;
  change: string;
  created_at: string;
}

export interface RecoveryCodesOut {
  recovery_codes: Array<string>;
}

export interface ReembedIn {
  target_provider: string;
  owner_module?: string;
  only_stale?: boolean;
  batch_size?: number;
}

export interface RegisterIn {
  email: string;
  password: string;
  display_name: string;
  tenant_name: string;
}

export interface RegressionOut {
  model_id: string;
  passed: boolean | null;
  detail: Record<string, unknown>;
}

export interface RejectIn {
  reason: string;
}

export interface RelationshipCreate {
  source_id: string;
  target_id: string;
  type: string;
  evidence: Array<EvidenceRef>;
  weight?: number;
}

export interface RelationshipOut {
  id: string;
  source_id: string;
  target_id: string;
  type: string;
  evidence: Array<EvidenceRef>;
  weight: number;
  status: EntityStatus;
  extraction_method: string;
  created_at: string;
}

export interface ReleaseCreate {
  proposal_id: string;
  stages?: Array<number>;
  approval_id: string;
}

export interface ReleaseOut {
  id: string;
  proposal_id: string;
  target: ConfigTarget;
  target_key: string;
  status: ReleaseStatus;
  stages: Array<number>;
  current_stage_index: number;
  config_version: number;
  previous_version: number | null;
  change: Record<string, unknown>;
  approval_id: string;
  approved_by: string;
  rollback_reason?: string | null;
  auto_rolled_back?: boolean;
  created_by: string;
  created_at: string;
  updated_at: string;
}

export interface ReleaseRecordOut {
  id: string;
  idea_id: string;
  approved_by: string;
  note: string;
  artifact_hashes: Record<string, string>;
  deploys_nothing?: boolean;
  created_at: string;
}

export type ReleaseStatus = "pending_approval" | "staged" | "active" | "monitoring" | "rolled_back" | "failed" | "completed";

export interface ReliabilityBin {
  lower: number;
  upper: number;
  count: number;
  mean_confidence: number | null;
  accuracy: number | null;
}

export interface ReportCreate {
  project_id: string;
  title?: string | null;
  experiment_ids?: Array<string>;
  simulation_run_ids?: Array<string>;
}

export interface ReportListItem {
  id: string;
  project_id: string;
  title: string;
  status: ReportStatus;
  created_at: string;
}

export interface ReportOut {
  id: string;
  project_id: string;
  title: string;
  status: ReportStatus;
  sections: Array<ReportSection>;
  citation_check: CitationCheckOut;
  generated_from: Record<string, number>;
  created_by: string;
  created_at: string;
}

export interface ReportSection {
  key: string;
  title: string;
  markdown: string;
  record_refs: Array<string>;
  empty?: boolean;
}

export type ReportStatus = "generated" | "integrity_failed" | "empty";

export interface ReproInfo {
  seed: number | null;
  env_hash: string;
  python: string;
  packages: Record<string, string>;
  config_hash: string;
  dataset_version_id?: string | null;
  code_ref?: string | null;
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

export interface RerankIn {
  query: string;
  candidates: Array<string>;
  reranker?: string | null;
  top_k?: number | null;
}

export interface RerankItem {
  index: number;
  score: number;
  text: string;
}

export interface RerankOut {
  reranker: string;
  neural: boolean;
  items: Array<RerankItem>;
}

export interface ResearchEntryCreate {
  title: string;
  area: string;
  summary: string;
  references?: Array<string>;
}

export interface ResearchEntryOut {
  id: string;
  title: string;
  area: string;
  summary: string;
  references: Array<string>;
  maturity?: string;
  hardware_claims?: boolean;
  created_by: string;
  created_at: string;
}

export interface ResetPasswordIn {
  token: string;
  new_password: string;
}

export interface ResolveIn {
  task_type?: string;
  capabilities?: Array<string>;
  requested_model_id?: string | null;
  min_context_window?: number | null;
}

export interface RestoreIn {
  target?: string;
  approval_id?: string | null;
}

export interface RestoreOut {
  backup_id: string;
  target: string;
  restored_path?: string | null;
  restored_counts: Record<string, number>;
  ok: boolean;
  detail?: string;
}

export interface RetentionIn {
  keep_last: number;
  keep_days?: number | null;
}

export interface RetentionOut {
  keep_last: number;
  keep_days?: number | null;
}

export type RetentionPolicy = "keep" | "ttl" | "session";

export type RetentionStatus = "keep" | "review_by" | "expire";

export interface ReviewDecisionIn {
  decision: string;
  note: string;
  approval_id?: string | null;
}

export interface ReviewItemOut {
  id: string;
  kind: ReviewKind;
  status: ReviewStatus;
  title: string;
  summary: string;
  ref_module: string;
  ref_id: string;
  evidence?: Array<Record<string, unknown>>;
  requested_by?: string | null;
  resolved_by?: string | null;
  resolution_note?: string | null;
  created_at: string;
  resolved_at?: string | null;
}

export type ReviewKind = "research_finding" | "hypothesis" | "knowledge_candidate" | "report" | "discovery_gate" | "other";

export interface ReviewRequestOut {
  review_item_id: string;
  status: string;
}

export interface ReviewResolveIn {
  outcome: ReviewStatus;
  note?: string | null;
}

export type ReviewStatus = "pending" | "accepted" | "rejected" | "needs_work";

export type RiskLevel = "low" | "medium" | "high" | "critical";

export interface RlsScriptOut {
  sql: string;
  tables: Array<string>;
  executed_against_postgres?: boolean;
  warnings?: Array<string>;
}

export interface RlsStatusOut {
  dialect: string;
  active: boolean;
  tenant_tables: Array<string>;
  tables_with_policy: Array<string>;
  missing_policy: Array<string>;
  executed_against_postgres?: boolean;
  note?: string;
}

export interface RoleCreate {
  name: string;
  description?: string;
  permissions: Array<string>;
}

export interface RoleOut {
  id?: string | null;
  name: string;
  description?: string;
  permissions: Array<string>;
  builtin?: boolean;
}

export interface RoleUpdate {
  description?: string | null;
  permissions?: Array<string> | null;
}

export interface RollbackIn {
  reason: string;
}

export interface RollbackOut {
  name: string;
  restored_version: number;
  previous_active_version: number | null;
}

export interface RosterEntryOut {
  key: string;
  name: string;
  role: string;
  seeded: boolean;
  enabled: boolean;
  maturity: Maturity;
  handler: string;
  scopes: Array<string>;
  tools: Array<string>;
}

export interface RotateOut {
  deleted: Array<string>;
  kept: number;
}

export interface RouteDecision {
  model_id: string;
  provider_id: string;
  provider_kind: ProviderKind;
  model_name: string;
  simulated: boolean;
  reason: string;
  fallbacks: Array<string>;
}

export interface RoutingPolicyOut {
  strategy: RoutingStrategy;
  default_model_id: string | null;
  preference: Array<string>;
  allow_simulated_fallback: boolean;
}

export interface RoutingPolicyUpdate {
  strategy?: RoutingStrategy | null;
  default_model_id?: string | null;
  preference?: Array<string> | null;
  allow_simulated_fallback?: boolean | null;
}

export type RoutingStrategy = "local_first" | "cost" | "latency" | "quality";

export interface RunCounters {
  steps?: number;
  tool_calls?: number;
  messages?: number;
  max_depth_seen?: number;
  failures?: number;
}

export interface RunLimits {
  max_steps?: number;
  max_tool_calls?: number;
  max_depth?: number;
  max_messages?: number;
  max_seconds?: number;
}

export interface RunTestSummary {
  total?: number;
  passed?: number;
  failed?: number;
  errors?: number;
  details?: Array<Record<string, unknown>>;
}

export interface SandboxArtifactOut {
  name: string;
  size: number;
  sha256: string;
  content_type: string;
}

export type SandboxBackendName = "subprocess" | "container";

export interface SandboxBackendOut {
  name: SandboxBackendName;
  availability: Availability;
  guarantees: GuaranteeReport;
  detail?: string;
}

export interface SandboxCapabilitiesOut {
  backends: Array<SandboxBackendOut>;
  languages: Array<string>;
  static_tools: Record<string, boolean>;
  statement: string;
}

export interface SandboxRunIn {
  language?: string;
  code: string;
  tests?: string | null;
  files?: Record<string, string>;
  backend?: SandboxBackendName;
  isolation?: IsolationLevel;
  timeout_seconds?: number;
  memory_mb?: number;
  static_analysis?: boolean;
  purpose?: "manual" | "eval" | "innovation" | "evolution" | "training";
  approval_id?: string | null;
}

export interface SandboxRunOut {
  status: SandboxRunStatus;
  backend: SandboxBackendName;
  isolation_requested: IsolationLevel;
  guarantees: GuaranteeReport;
  exit_code?: number | null;
  stdout?: string;
  stderr?: string;
  duration_ms?: number;
  timed_out?: boolean;
  tests?: RunTestSummary | null;
  static_analysis?: StaticAnalysisOut | null;
  artifacts?: Array<string>;
  refused_reason?: string | null;
  id: string;
  purpose: "manual" | "eval" | "innovation" | "evolution" | "training";
  code_sha256: string;
  created_by: string;
  created_at: string;
  finished_at?: string | null;
}

export type SandboxRunStatus = "queued" | "running" | "succeeded" | "failed" | "timeout" | "refused" | "error";

export type ScanVerdict = "clean" | "suspicious" | "blocked";

export interface ScenarioCreate {
  name: string;
  domain: string;
  parameters?: Record<string, unknown>;
  assumptions: string;
  validation_notes: string;
  description?: string;
}

export interface ScenarioOut {
  id: string;
  name: string;
  domain: string;
  parameters: Record<string, unknown>;
  assumptions: string;
  validation_notes: string;
  description: string;
  version: number;
  run_count?: number;
  created_by: string;
  created_at: string;
  updated_at: string;
}

export interface ScenarioUpdate {
  name?: string | null;
  parameters?: Record<string, unknown> | null;
  assumptions?: string | null;
  validation_notes?: string | null;
  description?: string | null;
}

export interface SchedulerStatusOut {
  running: boolean;
  resumable?: boolean;
  last_tick_at: string | null;
  tick_seconds: number;
  jobs_total: number;
  jobs_active: number;
  jobs_due: number;
  note?: string;
}

export interface ScoreBreakdown {
  source: number;
  licence: number;
  reliability: number;
  freshness: number;
  total: number;
}

export interface SearchAndAddIn {
  query: string;
  sources?: Array<SourceName>;
  limit?: number;
}

export interface SearchHit {
  conversation_id: string;
  conversation_title: string;
  message_id: string;
  role: MessageRole;
  snippet: string;
  created_at: string;
}

export interface SearchHitOut {
  record: MemoryRecordOut;
  score: number;
  keyword_score: number;
  semantic_score: number;
  embedding_model?: string;
}

export interface SearchIn {
  query: string;
  k?: number;
  mode?: string;
  kinds?: Array<RecordKind> | null;
  min_verification?: Verification | null;
  tags?: Array<string> | null;
}

export interface SearchPreviewOut {
  records: Array<SourceRecord>;
  errors: Array<Record<string, unknown>>;
}

export interface SecurityOverview {
  stop: StopStateOut;
  pending_approvals: number;
  findings_24h: number;
  blocked_24h: number;
  risk_counts_24h: Record<string, number>;
  policies_enabled: number;
}

export interface SecurityReviewIn {
  verdict: string;
  findings?: Array<string>;
  notes?: string;
}

export interface SeedOut {
  created: Array<string>;
  existing: Array<string>;
}

export interface SelfAssessmentOut {
  generated_at: string;
  assessments: Array<CapabilityAssessment>;
  limits: Array<string>;
  data_sources: Array<string>;
  empty: boolean;
  statement?: string;
}

export type Sensitivity = "public" | "internal" | "confidential";

export interface SessionInfoOut {
  id: string;
  created_at: string;
  last_used_at?: string | null;
  expires_at: string;
  user_agent?: string | null;
  ip?: string | null;
  current?: boolean;
  revoked?: boolean;
}

export interface SessionOut {
  user: UserOut;
  tenant: TenantOut;
  permissions: Array<string>;
  expires_at: string;
  csrf_token: string;
}

export interface SettingsUpdate {
  default_model_id?: string | null;
  chat_temperature?: number | null;
  chat_max_tokens?: number | null;
  memory_default_retention_days?: number | null;
  require_approval_for_high_risk?: boolean | null;
  allow_cloud_compute?: boolean | null;
}

export type Severity = "info" | "warning" | "critical";

export interface SimDomainOut {
  name: string;
  label: string;
  category: string;
  availability: Availability;
  parameters: Array<DomainParam>;
  assumptions: string;
  analytic_checks: Array<string>;
  detail?: string;
}

export interface SimEngineStatusOut {
  mode?: string;
  domains: number;
  external_engines: Record<string, Availability>;
}

export interface SimRunCreate {
  seed?: number;
  overrides?: Record<string, unknown>;
  async_task?: boolean;
}

export interface SimRunOut {
  id: string;
  scenario_id: string;
  scenario_version: number;
  domain: string;
  state: SimRunState;
  seed: number;
  parameters: Record<string, unknown>;
  summary: Record<string, unknown>;
  series_keys: Array<string>;
  mode?: string;
  assumptions: string;
  duration_ms?: number | null;
  task_id?: string | null;
  error?: string | null;
  created_by: string;
  created_at: string;
}

export type SimRunState = "queued" | "running" | "succeeded" | "failed" | "cancelled";

export interface SourceError {
  source: SourceName;
  status: SourceStatus;
  detail?: string;
  retry_after_seconds?: number | null;
}

export interface SourceHealth {
  source: SourceName;
  availability: Availability;
  live_verified?: boolean;
  rate_limit_per_second: number;
  cache_entries?: number;
  detail?: string;
}

export type SourceName = "arxiv" | "crossref" | "openalex" | "pubmed";

export interface SourceRecord {
  source: SourceName;
  external_id: string;
  title: string;
  authors?: Array<string>;
  abstract?: string;
  published_date?: string | null;
  doi?: string | null;
  url?: string | null;
  venue?: string | null;
  license?: string | null;
  attribution?: string;
  cited_by_count?: number | null;
  retrieved_at: string;
}

export interface SourceRef {
  type: "user" | "upload" | "conversation" | "url" | "tool" | "model";
  ref?: string | null;
  note?: string | null;
}

export interface SourceSearchIn {
  query: string;
  sources?: Array<SourceName>;
  limit?: number;
  year_from?: number | null;
  year_to?: number | null;
  use_cache?: boolean;
}

export interface SourceSearchOut {
  query: string;
  results: Array<SourceRecord>;
  errors: Array<SourceError>;
  from_cache?: Array<SourceName>;
}

export type SourceStatus = "ok" | "cached" | "offline" | "rate_limited" | "blocked" | "error" | "disabled";

export interface SplitDatasetIn {
  ratios?: [number, number, number];
  seed?: number;
}

export interface SplitIn {
  items: Array<DatasetItem>;
  ratios?: [number, number, number];
  seed?: number;
  group_key?: string | null;
}

export interface SplitOut {
  train: Array<string>;
  validation: Array<string>;
  test: Array<string>;
  leakage: LeakageReport;
  seed: number;
}

export type Stage = "observation" | "diagnosis" | "proposal" | "experiment" | "benchmark" | "security_review" | "approval" | "deployment" | "monitoring" | "rejected" | "rolled_back" | "completed";

export interface StageChangeIn {
  stage: ModelStage;
  approval_id?: string | null;
}

export interface StageOut {
  stage: DiscoveryStage;
  status: StageStatus;
  summary: string;
  record_refs: Array<string>;
  started_at: string | null;
  finished_at: string | null;
}

export type StageStatus = "pending" | "running" | "done" | "awaiting_review" | "rejected" | "skipped" | "failed";

export interface StaticAnalysisOut {
  tools_run: Array<string>;
  tools_unavailable: Array<string>;
  findings: Array<StaticFinding>;
  blocked: boolean;
}

export interface StaticFinding {
  tool: string;
  rule: string;
  severity: string;
  line?: number | null;
  message: string;
}

export interface StopIn {
  scope?: StopScope;
  reason: string;
}

export type StopScope = "all" | "tasks" | "generation";

export interface StopStateOut {
  active: boolean;
  scope?: StopScope | null;
  reason?: string | null;
  engaged_by?: string | null;
  engaged_at?: string | null;
}

export type StorageBackend = "local" | "s3";

export interface StorageObjectOut {
  id: string;
  namespace: Namespace;
  name: string;
  key: string;
  size: number;
  sha256: string;
  content_type: string;
  backend: StorageBackend;
  created_by?: string | null;
  created_at: string;
}

export interface StorageStatusOut {
  backend: StorageBackend;
  availability: Availability;
  s3_configured?: boolean;
  s3_verified_live?: boolean;
  objects?: number;
  bytes?: number;
  detail?: string;
}

export interface StorageVerifyOut {
  checked: number;
  corrupt: Array<string>;
  missing: Array<string>;
  ok: boolean;
}

export type SuiteCategory = "reasoning" | "math" | "coding" | "retrieval" | "tool_use" | "long_horizon" | "error_recovery";

export interface SuiteDelta {
  suite_key: string;
  score_a: number | null;
  score_b: number | null;
  delta: number | null;
  regressed_items: Array<string>;
  improved_items: Array<string>;
}

export interface SuiteOut {
  key: string;
  title: string;
  category: SuiteCategory;
  version: string;
  item_count: number;
  dataset_path: string;
  checker_kinds: Array<CheckerKind>;
  licence: string;
  available?: boolean;
  unavailable_reason?: string | null;
}

export interface SuiteScore {
  suite_key: string;
  category: SuiteCategory;
  total: number;
  executed: number;
  passed: number;
  failed: number;
  errors: number;
  score: number | null;
  version: string;
}

export interface TaskCreate {
  kind: string;
  title: string;
  input?: Record<string, unknown>;
  priority?: number;
  budget?: BudgetEnvelope | null;
}

export interface TaskDetail {
  id: string;
  kind: string;
  title: string;
  status: TaskStatus;
  priority: number;
  progress: number;
  created_by: string;
  input: Record<string, unknown>;
  result: Record<string, unknown> | null;
  error: string | null;
  attempt: number;
  checkpoint?: Record<string, unknown> | null;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
  updated_at: string;
  steps?: Array<TaskStepOut>;
}

export interface TaskEventOut {
  seq: number;
  task_id: string;
  type: string;
  data: Record<string, unknown>;
  ts: string;
}

export interface TaskKindOut {
  kind: string;
  description: string;
  input_schema: Record<string, unknown>;
  risk_level: string;
  maturity: string;
}

export interface TaskOut {
  id: string;
  kind: string;
  title: string;
  status: TaskStatus;
  priority: number;
  progress: number;
  created_by: string;
  input: Record<string, unknown>;
  result: Record<string, unknown> | null;
  error: string | null;
  attempt: number;
  checkpoint?: Record<string, unknown> | null;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
  updated_at: string;
}

export interface TaskRefOut {
  task_id: string;
  kind: string;
  status?: string;
}

export interface TaskStats {
  counts_by_status: Record<string, number>;
  avg_duration_seconds: number | null;
  success_rate_7d: number | null;
}

export type TaskStatus = "queued" | "running" | "waiting_approval" | "paused" | "succeeded" | "failed" | "cancelled" | "interrupted";

export interface TaskStepOut {
  index: number;
  name: string;
  status: string;
  started_at?: string | null;
  finished_at?: string | null;
  detail?: string | null;
}

export interface TelemetryStatusOut {
  otel: OtelStatus;
  prometheus_enabled: boolean;
  gpu: GpuMetricsOut;
  span_kinds: Array<string>;
  dashboards_validated?: boolean;
}

export interface TenantOut {
  id: string;
  name: string;
  slug: string;
}

export interface TenantSettings {
  default_model_id?: string | null;
  theme?: "dark";
  chat_temperature?: number;
  chat_max_tokens?: number;
  memory_default_retention_days?: number | null;
  require_approval_for_high_risk?: boolean;
  audit_retention_days?: number;
  allow_cloud_compute?: boolean;
}

export interface ToolExecuteIn {
  args?: Record<string, unknown>;
  agent_key?: string | null;
  approval_id?: string | null;
}

export interface ToolExecutionOut {
  id: string;
  tool: string;
  agent_key?: string | null;
  run_id?: string | null;
  status: ToolStatus;
  args_hash: string;
  args_preview?: Record<string, unknown>;
  output_preview?: string | null;
  error?: string | null;
  risk_level: RiskLevel;
  duration_ms: number;
  created_by: string;
  created_at: string;
}

export interface ToolOut {
  name: string;
  description: string;
  input_schema: Record<string, unknown>;
  risk_level: RiskLevel;
  requires_approval: boolean;
  timeout_seconds: number;
  availability: Availability;
  enabled: boolean;
  builtin?: boolean;
  egress?: boolean;
}

export interface ToolResult {
  status: ToolStatus;
  output?: unknown;
  error?: string | null;
  duration_ms?: number;
  untrusted?: boolean;
  scan_verdict?: string | null;
  approval_id?: string | null;
}

export type ToolStatus = "succeeded" | "failed" | "denied" | "approval_required" | "timeout" | "blocked";

export interface ToolUpdate {
  enabled?: boolean | null;
  timeout_seconds?: number | null;
}

export interface TraceSummaryIn {
  run_id?: string | null;
  task_id?: string | null;
}

export interface TraceSummaryOut {
  source: string;
  ref_id: string;
  steps: Array<Record<string, unknown>>;
  summary: string;
  raw_reasoning_included?: boolean;
}

export interface TrainerOut {
  name: string;
  description: string;
  availability: Availability;
  requires_gpu: boolean;
  config_schema: Record<string, unknown>;
  detail?: string;
}

export interface UncertaintyIn {
  question?: string;
  answer: string;
  samples?: Array<string>;
  evidence_ids?: Array<string>;
}

export interface UncertaintyOut {
  uncertainty: number;
  method: string;
  signals: Record<string, number | null>;
  calibrated: boolean;
  calibration_n?: number;
  explanation: string;
}

export interface UnreadCountOut {
  unread: number;
}

export interface UploadOut {
  id: string;
  filename: string;
  content_type: string;
  size_bytes: number;
  sha256: string;
  purpose: string;
  scan_verdict: string;
  text_preview?: string | null;
  created_at: string;
}

export interface UsageBucket {
  key: string;
  requests: number;
  errors: number;
  prompt_tokens: number;
  completion_tokens: number;
  cost_usd: number;
  avg_latency_ms: number;
  p95_latency_ms?: number | null;
}

export interface UsagePoint {
  day: string;
  requests: number;
  tokens: number;
  cost_usd: number;
}

export interface UsageSummary {
  since: string;
  until: string;
  group_by: "model" | "provider" | "day" | "none";
  totals: UsageBucket;
  buckets: Array<UsageBucket>;
  simulated_requests: number;
}

export interface UserCreate {
  email: string;
  password: string;
  display_name: string;
  roles?: Array<string>;
}

export interface UserOut {
  id: string;
  tenant_id: string;
  email: string;
  display_name: string;
  roles: Array<string>;
  is_active: boolean;
  last_login_at?: string | null;
  created_at: string;
}

export interface UserRolesIn {
  roles: Array<string>;
}

export interface UserRolesOut {
  user_id: string;
  roles: Array<string>;
  permissions: Array<string>;
}

export interface UserUpdate {
  display_name?: string | null;
  is_active?: boolean | null;
}

export interface ValidateMessageOut {
  valid: boolean;
  errors?: Array<string>;
}

export interface ValidateOut {
  valid: boolean;
  errors?: Array<string>;
  warnings?: Array<string>;
}

export interface ValidateScenarioOut {
  valid: boolean;
  errors?: Array<string>;
  normalised_parameters?: Record<string, unknown> | null;
}

export interface ValidationPolicyIn {
  licence_allowlist?: Array<string> | null;
  allow_unknown_licence?: boolean | null;
  min_total_score?: number | null;
  review_band?: number | null;
  freshness_half_life_days?: number | null;
}

export interface ValidationPolicyOut {
  licence_allowlist: Array<string>;
  allow_unknown_licence: boolean;
  min_total_score: number;
  review_band: number;
  source_weights: Record<string, number>;
  freshness_half_life_days: number;
  retention_days_by_source: Record<string, number | null>;
}

export interface ValidationStatsOut {
  total: number;
  by_status: Record<string, number>;
  top_reject_reasons: Array<Record<string, unknown>>;
}

export interface VectorStatRow {
  owner_module: string;
  provider: string;
  model: string;
  dim: number;
  version: string;
  count: number;
}

export interface VectorStatsOut {
  rows: Array<VectorStatRow>;
  total: number;
  stale: number;
}

export type Verification = "unverified" | "user_verified" | "source_verified" | "disputed";

export type VerificationStatus = "verified" | "published" | "hypothesis" | "experimental" | "unresolved";

export interface VerifyIn {
  verification: Verification;
  note?: string | null;
}

export interface VersionOut {
  version: string;
  environment: string;
  python: string;
  commit?: string | null;
}

export interface VqeIn {
  num_qubits?: number;
  hamiltonian: Array<PauliTerm>;
  layers?: number;
  max_iter?: number;
  seed?: number;
}

export interface VqeOut {
  mode?: string;
  simulated?: boolean;
  energy: number;
  exact_ground_energy: number;
  abs_error: number;
  params: Array<number>;
  iterations: number;
  history: Array<number>;
  converged: boolean;
  extras?: Record<string, unknown>;
}

export interface WebhookCreate {
  url: string;
  secret: string;
  kinds?: Array<NotificationKind>;
  description?: string;
}

export interface WebhookOut {
  id: string;
  url: string;
  kinds: Array<NotificationKind>;
  enabled: boolean;
  has_secret?: boolean;
  description?: string;
  last_status?: string | null;
  last_attempt_at?: string | null;
  created_at: string;
}

export interface WebhookTestOut {
  status: string;
  http_status?: number | null;
  detail?: string;
}

export interface WorkflowCreate {
  goal: string;
  agents?: Array<string>;
  limits?: RunLimits;
  require_plan_approval?: boolean;
  model_id?: string | null;
  input?: Record<string, unknown>;
}

export interface WorkflowDefOut {
  key: string;
  label: string;
  cadence_hint: Cadence;
  task_kind: string;
  description: string;
  default_params: Record<string, unknown>;
  available: boolean;
  unavailable_reason?: string | null;
}

export interface WorkflowOut {
  id: string;
  run_id: string;
  task_id: string;
  goal: string;
  status: WorkflowStatus;
  phase: WorkflowPhase;
  step_count: number;
  max_steps: number;
  plan?: Array<Record<string, unknown>> | null;
  result?: Record<string, unknown> | null;
  pending_approval_id?: string | null;
  simulated?: boolean;
  checkpoint_count?: number;
  created_by: string;
  created_at: string;
  finished_at?: string | null;
}

export type WorkflowPhase = "plan" | "delegate" | "collect" | "evaluate" | "synthesize" | "done";

export interface WorkflowResumeIn {
  approval_id: string;
}

export type WorkflowStatus = "queued" | "running" | "waiting_approval" | "succeeded" | "failed" | "cancelled" | "limit_exceeded";

export interface WorkloadIn {
  kind: string;
  est_memory_mb?: number;
  est_tokens?: number;
  needs_gpu?: boolean;
  latency_sensitive?: boolean;
  data_sensitivity?: Sensitivity;
}

export interface agent_analytics_CompareIn {
  agent_keys: Array<string>;
  since?: string | null;
  until?: string | null;
}

export interface agent_graph_CheckpointOut {
  id: string;
  workflow_id: string;
  seq: number;
  phase: WorkflowPhase;
  node: string;
  state_summary: Record<string, unknown>;
  created_at: string;
}

export type agent_messages_RunStatus = "pending" | "running" | "waiting_approval" | "succeeded" | "failed" | "cancelled" | "limit_exceeded";

export interface collab_FeedbackIn {
  target_type: string;
  target_id: string;
  rating: number;
  comment?: string | null;
  labels?: Array<string>;
  correctness?: boolean | null;
}

export interface collab_FeedbackOut {
  id: string;
  target_type: string;
  target_id: string;
  rating: number;
  comment: string | null;
  labels: Array<string>;
  correctness: boolean | null;
  created_by: string;
  created_at: string;
}

export interface collab_ProposalCreate {
  mode?: CollabMode | null;
  domain?: string;
  title: string;
  summary?: string;
  action?: string | null;
  payload?: Record<string, unknown>;
  proposed_by_agent?: string | null;
}

export interface collab_ProposalOut {
  id: string;
  mode: CollabMode;
  effective_mode: CollabMode;
  domain: string;
  title: string;
  summary: string;
  action: string | null;
  payload: Record<string, unknown>;
  risk_level: RiskLevel;
  status: ProposalStatus;
  approval_id?: string | null;
  proposed_by: string;
  proposed_by_agent?: string | null;
  decided_by?: string | null;
  decision_note?: string | null;
  result?: Record<string, unknown> | null;
  created_at: string;
  decided_at?: string | null;
}

export interface common_Page_ProposalOut___1 {
  items: Array<collab_ProposalOut>;
  next_cursor?: string | null;
}

export interface common_Page_ProposalOut___2 {
  items: Array<evo_pipeline_ProposalOut>;
  next_cursor?: string | null;
}

export interface consolidation_RunCreate {
  kind?: ConsolidationKind;
  dry_run?: boolean;
  similarity_threshold?: number;
}

export interface consolidation_RunOut {
  id: string;
  kind: ConsolidationKind;
  state: consolidation_RunState;
  dry_run: boolean;
  task_id: string | null;
  summary: Record<string, unknown>;
  error?: string | null;
  created_by: string;
  created_at: string;
  finished_at?: string | null;
}

export type consolidation_RunState = "queued" | "running" | "succeeded" | "failed";

export interface conversations_FeedbackIn {
  rating: "up" | "down";
  comment?: string | null;
  tags?: Array<string>;
}

export interface conversations_FeedbackOut {
  message_id: string;
  rating: "up" | "down";
  comment: string | null;
  tags: Array<string>;
  created_at: string;
}

export interface discovery_DiscoveryOut {
  id: string;
  domain: string;
  question: string;
  status: DiscoveryStatus;
  current_stage: DiscoveryStage | null;
  review_gates: Array<DiscoveryStage>;
  project_id: string | null;
  experiment_ids: Array<string>;
  simulation_run_ids: Array<string>;
  report_id: string | null;
  task_id: string | null;
  conclusion: string | null;
  simulated_components: Array<string>;
  created_by: string;
  created_at: string;
  finished_at?: string | null;
}

export interface eval_bench_CompareRunsIn {
  run_a: string;
  run_b: string;
}

export interface eval_bench_CompareRunsOut {
  run_a: string;
  run_b: string;
  deltas: Array<SuiteDelta>;
  comparable: boolean;
  notes: Array<string>;
}

export type eval_bench_RunState = "queued" | "running" | "completed" | "failed" | "cancelled";

export interface evo_pipeline_AdvanceIn {
  to_stage: Stage;
  baseline_run_id?: string | null;
  candidate_run_id?: string | null;
  sandbox_run_id?: string | null;
  note?: string | null;
}

export interface evo_pipeline_ProposalCreate {
  title: string;
  observation_ids: Array<string>;
  diagnosis: string;
  kind: CandidateKind;
  target: string;
  change: Record<string, unknown>;
  rationale?: string;
}

export interface evo_pipeline_ProposalOut {
  id: string;
  title: string;
  stage: Stage;
  kind: CandidateKind;
  target: string;
  change: Record<string, unknown>;
  diagnosis: string;
  rationale: string;
  observation_ids: Array<string>;
  baseline_run_id?: string | null;
  candidate_run_id?: string | null;
  sandbox_run_id?: string | null;
  security_review_id?: string | null;
  approval_id?: string | null;
  release_id?: string | null;
  deployable: boolean;
  proposed_by: string;
  approved_by?: string | null;
  rejection_reason?: string | null;
  created_at: string;
  updated_at: string;
}

export interface evo_pipeline_ScanIn {
  since_hours?: number;
  min_eval_score?: number;
}

export interface evo_pipeline_ScanOut {
  created: number;
  skipped_existing: number;
  observations: Array<ObservationOut>;
}

export interface experiments_DatasetCreate {
  name: string;
  description?: string;
  license: string;
  source: string;
}

export interface experiments_DatasetOut {
  id: string;
  name: string;
  description: string;
  license: string;
  source: string;
  latest_version: number;
  created_by: string;
  created_at: string;
}

export interface experiments_RunCreate {
  seed?: number;
  config_overrides?: Record<string, unknown>;
}

export interface experiments_RunOut {
  id: string;
  experiment_id: string;
  state: experiments_RunState;
  seed: number;
  config: Record<string, unknown>;
  results: Record<string, unknown>;
  repro: ReproInfo | null;
  task_id: string | null;
  simulated?: boolean;
  error?: string | null;
  reproduction_of?: string | null;
  created_at: string;
  finished_at?: string | null;
}

export type experiments_RunState = "queued" | "running" | "succeeded" | "failed" | "cancelled";

export interface gateway_CircuitOut {
  provider_id: string;
  provider_name: string;
  state: CircuitState;
  consecutive_failures: number;
  opened_at?: string | null;
  next_probe_at?: string | null;
  last_error?: string | null;
}

export interface gateway_DiscoveryOut {
  providers_checked: number;
  models_added: number;
  models_updated: number;
  errors: Array<Record<string, string>>;
}

export interface gateway_ProviderOut {
  id: string;
  name: string;
  kind: ProviderKind;
  base_url: string | null;
  has_api_key: boolean;
  default_model: string | null;
  enabled: boolean;
  status: ProviderStatus;
  status_detail?: string;
  simulated: boolean;
  last_checked_at?: string | null;
  config?: Record<string, unknown>;
}

export interface innovation_AdvanceIn {
  to_stage: IdeaStage;
  notes?: string;
  evaluation?: Record<string, unknown> | null;
}

export interface learning_sched_JobCreate {
  name: string;
  workflow: string;
  cadence?: Cadence;
  interval_minutes?: number | null;
  hour_utc?: number;
  weekday?: number | null;
  day_of_month?: number | null;
  params?: Record<string, unknown>;
  failure_policy?: FailurePolicy;
  budget?: JobBudget;
  enabled?: boolean;
}

export interface learning_sched_JobOut {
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
  last_status: learning_sched_RunStatus | null;
  consecutive_failures?: number;
  created_by: string;
  created_at: string;
}

export type learning_sched_RunStatus = "scheduled" | "running" | "succeeded" | "failed" | "skipped_budget" | "skipped_stopped" | "cancelled";

export interface quantum_CircuitOut {
  id: string;
  name: string;
  circuit: Circuit;
  description: string;
  created_by: string;
  created_at: string;
}

export interface quantum_providers_ProviderOut {
  name: string;
  mode: string;
  availability: Availability;
  version?: string | null;
  detail?: string;
}

export interface research_lab_CompareIn {
  paper_ids: Array<string>;
}

export interface security_ScanIn {
  text: string;
  source?: string;
}

export interface security_ScanOut {
  verdict: ScanVerdict;
  findings: Array<Finding>;
  scanner_version: string;
}

export interface sim_core_CompareRunsIn {
  run_ids: Array<string>;
  keys?: Array<string> | null;
}

export interface sim_core_CompareRunsOut {
  run_ids: Array<string>;
  rows: Array<Record<string, unknown>>;
  same_scenario: boolean;
  notes: Array<string>;
}

export interface training_CheckpointOut {
  id: string;
  job_id: string;
  epoch: number;
  metrics: Record<string, number>;
  object_id: string | null;
  sha256: string;
  created_at: string;
}

export interface training_DatasetCreate {
  name: string;
  task?: string;
  items: Array<Record<string, unknown>>;
  source: string;
  license: string;
  description?: string;
}

export interface training_DatasetOut {
  id: string;
  name: string;
  task: string;
  status: string;
  item_count: number;
  label_counts: Record<string, number>;
  duplicates_removed: number;
  source: string;
  license: string;
  sha256: string;
  errors: Array<string>;
  splits?: Record<string, number> | null;
  leakage?: LeakageReport | null;
  created_by: string;
  created_at: string;
}

export interface training_JobCreate {
  name: string;
  dataset_id: string;
  trainer?: string;
  config?: Record<string, unknown>;
}

export interface training_JobOut {
  id: string;
  name: string;
  dataset_id: string;
  trainer: string;
  config: Record<string, unknown>;
  state: JobState;
  task_id: string | null;
  metrics: Record<string, unknown>;
  model_id?: string | null;
  error?: string | null;
  simulated?: boolean;
  created_by: string;
  created_at: string;
  finished_at?: string | null;
}

export interface RouteInfo { method: string; path: string; perm: string | null; status: number }

export const ROUTES: RouteInfo[] = [
  { method: "POST", path: "/api/v1/auth/register", perm: null, status: 201 },
  { method: "POST", path: "/api/v1/auth/login", perm: null, status: 200 },
  { method: "POST", path: "/api/v1/auth/refresh", perm: null, status: 200 },
  { method: "POST", path: "/api/v1/auth/logout", perm: null, status: 204 },
  { method: "GET", path: "/api/v1/auth/me", perm: null, status: 200 },
  { method: "POST", path: "/api/v1/auth/password", perm: null, status: 204 },
  { method: "GET", path: "/api/v1/users", perm: "users:read", status: 200 },
  { method: "POST", path: "/api/v1/users", perm: "users:manage", status: 201 },
  { method: "GET", path: "/api/v1/users/{id}", perm: "users:read", status: 200 },
  { method: "PATCH", path: "/api/v1/users/{id}", perm: "users:manage", status: 200 },
  { method: "GET", path: "/api/v1/rbac/permissions", perm: "rbac:read", status: 200 },
  { method: "GET", path: "/api/v1/rbac/roles", perm: "rbac:read", status: 200 },
  { method: "POST", path: "/api/v1/rbac/roles", perm: "rbac:manage", status: 201 },
  { method: "PATCH", path: "/api/v1/rbac/roles/{id}", perm: "rbac:manage", status: 200 },
  { method: "DELETE", path: "/api/v1/rbac/roles/{id}", perm: "rbac:manage", status: 204 },
  { method: "GET", path: "/api/v1/rbac/users/{user_id}/roles", perm: "rbac:read", status: 200 },
  { method: "PUT", path: "/api/v1/rbac/users/{user_id}/roles", perm: "rbac:manage", status: 200 },
  { method: "GET", path: "/api/v1/audit/events", perm: "audit:read", status: 200 },
  { method: "GET", path: "/api/v1/audit/verify", perm: "audit:read", status: 200 },
  { method: "GET", path: "/api/v1/health/live", perm: null, status: 200 },
  { method: "GET", path: "/api/v1/health/ready", perm: null, status: 200 },
  { method: "GET", path: "/api/v1/health/modules", perm: "observability:read", status: 200 },
  { method: "GET", path: "/api/v1/metrics", perm: "observability:read", status: 200 },
  { method: "GET", path: "/api/v1/security/overview", perm: "security:read", status: 200 },
  { method: "GET", path: "/api/v1/security/policies", perm: "security:read", status: 200 },
  { method: "POST", path: "/api/v1/security/policies", perm: "security:manage", status: 201 },
  { method: "PATCH", path: "/api/v1/security/policies/{id}", perm: "security:manage", status: 200 },
  { method: "POST", path: "/api/v1/security/evaluate", perm: "security:read", status: 200 },
  { method: "GET", path: "/api/v1/security/approvals", perm: "security:read", status: 200 },
  { method: "GET", path: "/api/v1/security/approvals/{id}", perm: "security:read", status: 200 },
  { method: "POST", path: "/api/v1/security/approvals/{id}/decide", perm: "security:approve", status: 200 },
  { method: "GET", path: "/api/v1/security/stop", perm: "security:read", status: 200 },
  { method: "POST", path: "/api/v1/security/stop", perm: "security:stop", status: 200 },
  { method: "POST", path: "/api/v1/security/stop/release", perm: "security:stop", status: 200 },
  { method: "POST", path: "/api/v1/security/scan", perm: "security:read", status: 200 },
  { method: "GET", path: "/api/v1/security/findings", perm: "security:read", status: 200 },
  { method: "GET", path: "/api/v1/budgets", perm: "budgets:read", status: 200 },
  { method: "POST", path: "/api/v1/budgets", perm: "budgets:manage", status: 201 },
  { method: "PATCH", path: "/api/v1/budgets/{id}", perm: "budgets:manage", status: 200 },
  { method: "DELETE", path: "/api/v1/budgets/{id}", perm: "budgets:manage", status: 204 },
  { method: "POST", path: "/api/v1/budgets/check", perm: "budgets:read", status: 200 },
  { method: "GET", path: "/api/v1/providers", perm: "providers:read", status: 200 },
  { method: "POST", path: "/api/v1/providers", perm: "providers:manage", status: 201 },
  { method: "GET", path: "/api/v1/providers/{id}", perm: "providers:read", status: 200 },
  { method: "PATCH", path: "/api/v1/providers/{id}", perm: "providers:manage", status: 200 },
  { method: "DELETE", path: "/api/v1/providers/{id}", perm: "providers:manage", status: 204 },
  { method: "POST", path: "/api/v1/providers/{id}/test", perm: "providers:manage", status: 200 },
  { method: "GET", path: "/api/v1/models", perm: "models:read", status: 200 },
  { method: "POST", path: "/api/v1/models", perm: "models:manage", status: 201 },
  { method: "PATCH", path: "/api/v1/models/{id}", perm: "models:manage", status: 200 },
  { method: "DELETE", path: "/api/v1/models/{id}", perm: "models:manage", status: 204 },
  { method: "POST", path: "/api/v1/models/{id}/test", perm: "models:manage", status: 200 },
  { method: "POST", path: "/api/v1/models/discover", perm: "models:manage", status: 200 },
  { method: "GET", path: "/api/v1/routing/policy", perm: "models:read", status: 200 },
  { method: "PUT", path: "/api/v1/routing/policy", perm: "models:manage", status: 200 },
  { method: "POST", path: "/api/v1/routing/resolve", perm: "models:read", status: 200 },
  { method: "GET", path: "/api/v1/routing/circuits", perm: "models:read", status: 200 },
  { method: "GET", path: "/api/v1/usage/summary", perm: "budgets:read", status: 200 },
  { method: "GET", path: "/api/v1/usage/timeseries", perm: "budgets:read", status: 200 },
  { method: "GET", path: "/api/v1/conversations", perm: "chat:use", status: 200 },
  { method: "POST", path: "/api/v1/conversations", perm: "chat:use", status: 201 },
  { method: "GET", path: "/api/v1/conversations/search", perm: "chat:use", status: 200 },
  { method: "GET", path: "/api/v1/conversations/{id}", perm: "chat:use", status: 200 },
  { method: "PATCH", path: "/api/v1/conversations/{id}", perm: "chat:use", status: 200 },
  { method: "DELETE", path: "/api/v1/conversations/{id}", perm: "chat:use", status: 204 },
  { method: "GET", path: "/api/v1/conversations/{id}/messages", perm: "chat:use", status: 200 },
  { method: "POST", path: "/api/v1/chat/stream", perm: "chat:use", status: 200 },
  { method: "POST", path: "/api/v1/chat/stop", perm: "chat:use", status: 200 },
  { method: "POST", path: "/api/v1/chat/messages/{id}/retry", perm: "chat:use", status: 200 },
  { method: "POST", path: "/api/v1/chat/messages/{id}/feedback", perm: "chat:use", status: 200 },
  { method: "GET", path: "/api/v1/chat/conversations/{id}/export", perm: "chat:use", status: 200 },
  { method: "POST", path: "/api/v1/uploads", perm: "chat:use", status: 201 },
  { method: "GET", path: "/api/v1/uploads", perm: "chat:use", status: 200 },
  { method: "GET", path: "/api/v1/uploads/{id}", perm: "chat:use", status: 200 },
  { method: "GET", path: "/api/v1/uploads/{id}/content", perm: "chat:use", status: 200 },
  { method: "DELETE", path: "/api/v1/uploads/{id}", perm: "chat:use", status: 204 },
  { method: "GET", path: "/api/v1/tasks/kinds", perm: "tasks:read", status: 200 },
  { method: "GET", path: "/api/v1/tasks/stats", perm: "tasks:read", status: 200 },
  { method: "POST", path: "/api/v1/tasks", perm: "tasks:create", status: 202 },
  { method: "GET", path: "/api/v1/tasks", perm: "tasks:read", status: 200 },
  { method: "GET", path: "/api/v1/tasks/{id}", perm: "tasks:read", status: 200 },
  { method: "POST", path: "/api/v1/tasks/{id}/cancel", perm: "tasks:create", status: 200 },
  { method: "POST", path: "/api/v1/tasks/{id}/resume", perm: "tasks:create", status: 200 },
  { method: "GET", path: "/api/v1/tasks/{id}/events", perm: "tasks:read", status: 200 },
  { method: "GET", path: "/api/v1/tasks/{id}/events/stream", perm: "tasks:read", status: 200 },
  { method: "GET", path: "/api/v1/compute/hardware", perm: "compute:read", status: 200 },
  { method: "GET", path: "/api/v1/compute/status", perm: "compute:read", status: 200 },
  { method: "GET", path: "/api/v1/compute/limits", perm: "compute:read", status: 200 },
  { method: "PUT", path: "/api/v1/compute/limits", perm: "compute:manage", status: 200 },
  { method: "POST", path: "/api/v1/compute/decide", perm: "compute:read", status: 200 },
  { method: "POST", path: "/api/v1/memory/records", perm: "memory:write", status: 201 },
  { method: "GET", path: "/api/v1/memory/records", perm: "memory:read", status: 200 },
  { method: "GET", path: "/api/v1/memory/records/{id}", perm: "memory:read", status: 200 },
  { method: "PATCH", path: "/api/v1/memory/records/{id}", perm: "memory:write", status: 200 },
  { method: "DELETE", path: "/api/v1/memory/records/{id}", perm: "memory:write", status: 204 },
  { method: "POST", path: "/api/v1/memory/records/{id}/verify", perm: "memory:manage", status: 200 },
  { method: "POST", path: "/api/v1/memory/records/{id}/release", perm: "memory:manage", status: 200 },
  { method: "POST", path: "/api/v1/memory/search", perm: "memory:read", status: 200 },
  { method: "GET", path: "/api/v1/memory/stats", perm: "memory:read", status: 200 },
  { method: "POST", path: "/api/v1/memory/purge-expired", perm: "memory:manage", status: 200 },
  { method: "GET", path: "/api/v1/integrations", perm: "integrations:read", status: 200 },
  { method: "GET", path: "/api/v1/integrations/{key}", perm: "integrations:read", status: 200 },
  { method: "POST", path: "/api/v1/integrations/{key}/test", perm: "integrations:test", status: 200 },
  { method: "GET", path: "/api/v1/intelligence/modules", perm: "system:read", status: 200 },
  { method: "GET", path: "/api/v1/overview/state", perm: "system:read", status: 200 },
  { method: "GET", path: "/api/v1/system/modules", perm: "system:read", status: 200 },
  { method: "GET", path: "/api/v1/system/version", perm: "system:read", status: 200 },
  { method: "GET", path: "/api/v1/system/analytics/query", perm: "system:read", status: 200 },
  { method: "GET", path: "/api/v1/system/analytics/export", perm: "system:read", status: 200 },
  { method: "GET", path: "/api/v1/settings", perm: "settings:read", status: 200 },
  { method: "PATCH", path: "/api/v1/settings", perm: "settings:manage", status: 200 },
  { method: "GET", path: "/api/v1/tools", perm: "tools:read", status: 200 },
  { method: "GET", path: "/api/v1/tools/allowlists", perm: "tools:read", status: 200 },
  { method: "GET", path: "/api/v1/tools/allowlists/{agent_key}", perm: "tools:read", status: 200 },
  { method: "PUT", path: "/api/v1/tools/allowlists/{agent_key}", perm: "tools:manage", status: 200 },
  { method: "GET", path: "/api/v1/tools/executions", perm: "tools:read", status: 200 },
  { method: "GET", path: "/api/v1/tools/executions/{id}", perm: "tools:read", status: 200 },
  { method: "PATCH", path: "/api/v1/tools/{name}", perm: "tools:manage", status: 200 },
  { method: "POST", path: "/api/v1/tools/{name}/execute", perm: "tools:execute", status: 200 },
  { method: "GET", path: "/api/v1/collab/modes", perm: "collab:read", status: 200 },
  { method: "GET", path: "/api/v1/collab/settings", perm: "collab:read", status: 200 },
  { method: "PUT", path: "/api/v1/collab/settings", perm: "collab:review", status: 200 },
  { method: "POST", path: "/api/v1/collab/proposals", perm: "collab:write", status: 201 },
  { method: "GET", path: "/api/v1/collab/proposals", perm: "collab:read", status: 200 },
  { method: "GET", path: "/api/v1/collab/proposals/{id}", perm: "collab:read", status: 200 },
  { method: "POST", path: "/api/v1/collab/proposals/{id}/decision", perm: "collab:review", status: 200 },
  { method: "POST", path: "/api/v1/collab/proposals/{id}/execute", perm: "collab:write", status: 200 },
  { method: "POST", path: "/api/v1/collab/feedback", perm: "collab:write", status: 201 },
  { method: "GET", path: "/api/v1/collab/feedback", perm: "collab:read", status: 200 },
  { method: "POST", path: "/api/v1/collab/expert-knowledge", perm: "collab:write", status: 201 },
  { method: "GET", path: "/api/v1/collab/review-queue", perm: "collab:read", status: 200 },
  { method: "POST", path: "/api/v1/collab/review-queue/{id}/resolve", perm: "collab:review", status: 200 },
  { method: "GET", path: "/api/v1/agents", perm: "agents:read", status: 200 },
  { method: "POST", path: "/api/v1/agents", perm: "agents:manage", status: 201 },
  { method: "GET", path: "/api/v1/agents/templates", perm: "agents:read", status: 200 },
  { method: "POST", path: "/api/v1/agents/templates/{key}/instantiate", perm: "agents:manage", status: 201 },
  { method: "GET", path: "/api/v1/agents/collaboration-rules", perm: "agents:read", status: 200 },
  { method: "POST", path: "/api/v1/agents/validate", perm: "agents:manage", status: 200 },
  { method: "GET", path: "/api/v1/agents/{id}", perm: "agents:read", status: 200 },
  { method: "PATCH", path: "/api/v1/agents/{id}", perm: "agents:manage", status: 200 },
  { method: "GET", path: "/api/v1/agents/{id}/versions", perm: "agents:read", status: 200 },
  { method: "POST", path: "/api/v1/agents/{id}/enable", perm: "agents:manage", status: 200 },
  { method: "POST", path: "/api/v1/agents/{id}/disable", perm: "agents:manage", status: 200 },
  { method: "DELETE", path: "/api/v1/agents/{id}", perm: "agents:manage", status: 204 },
  { method: "GET", path: "/api/v1/agent-runs", perm: "agents:read", status: 200 },
  { method: "GET", path: "/api/v1/agent-runs/{id}", perm: "agents:read", status: 200 },
  { method: "GET", path: "/api/v1/agent-runs/{id}/messages", perm: "agents:read", status: 200 },
  { method: "GET", path: "/api/v1/agent-runs/{id}/graph", perm: "agents:read", status: 200 },
  { method: "POST", path: "/api/v1/agent-runs/{id}/cancel", perm: "agents:run", status: 200 },
  { method: "GET", path: "/api/v1/agent-runs/{id}/conflicts", perm: "agents:read", status: 200 },
  { method: "POST", path: "/api/v1/agent-conflicts/{id}/resolve", perm: "collab:review", status: 200 },
  { method: "POST", path: "/api/v1/agent-messages/validate", perm: "agents:read", status: 200 },
  { method: "GET", path: "/api/v1/agent-roster", perm: "agents:read", status: 200 },
  { method: "POST", path: "/api/v1/agent-roster/seed", perm: "agents:manage", status: 200 },
  { method: "POST", path: "/api/v1/agent-roster/{key}/invoke", perm: "agents:run", status: 200 },
  { method: "POST", path: "/api/v1/agent-workflows", perm: "agents:run", status: 201 },
  { method: "GET", path: "/api/v1/agent-workflows", perm: "agents:read", status: 200 },
  { method: "GET", path: "/api/v1/agent-workflows/{id}", perm: "agents:read", status: 200 },
  { method: "GET", path: "/api/v1/agent-workflows/{id}/checkpoints", perm: "agents:read", status: 200 },
  { method: "POST", path: "/api/v1/agent-workflows/{id}/resume", perm: "agents:run", status: 200 },
  { method: "POST", path: "/api/v1/agent-workflows/{id}/cancel", perm: "agents:run", status: 200 },
  { method: "GET", path: "/api/v1/agent-analytics/agents", perm: "agents:read", status: 200 },
  { method: "GET", path: "/api/v1/agent-analytics/agents/{key}", perm: "agents:read", status: 200 },
  { method: "POST", path: "/api/v1/agent-analytics/compare", perm: "agents:read", status: 200 },
  { method: "GET", path: "/api/v1/embeddings/providers", perm: "embeddings:read", status: 200 },
  { method: "POST", path: "/api/v1/embeddings/embed", perm: "embeddings:read", status: 200 },
  { method: "POST", path: "/api/v1/embeddings/rerank", perm: "embeddings:read", status: 200 },
  { method: "GET", path: "/api/v1/embeddings/stats", perm: "embeddings:read", status: 200 },
  { method: "POST", path: "/api/v1/embeddings/reembed", perm: "embeddings:manage", status: 202 },
  { method: "GET", path: "/api/v1/embeddings/pgvector-spec", perm: "embeddings:read", status: 200 },
  { method: "GET", path: "/api/v1/research/sources", perm: "research:read", status: 200 },
  { method: "POST", path: "/api/v1/research/sources/search", perm: "research:source", status: 200 },
  { method: "GET", path: "/api/v1/research/sources/lookup", perm: "research:source", status: 200 },
  { method: "GET", path: "/api/v1/research/projects", perm: "research:read", status: 200 },
  { method: "POST", path: "/api/v1/research/projects", perm: "research:write", status: 201 },
  { method: "GET", path: "/api/v1/research/projects/{id}", perm: "research:read", status: 200 },
  { method: "PATCH", path: "/api/v1/research/projects/{id}", perm: "research:write", status: 200 },
  { method: "GET", path: "/api/v1/research/projects/{id}/papers", perm: "research:read", status: 200 },
  { method: "POST", path: "/api/v1/research/projects/{id}/papers", perm: "research:write", status: 201 },
  { method: "POST", path: "/api/v1/research/projects/{id}/papers/import", perm: "research:source", status: 201 },
  { method: "POST", path: "/api/v1/research/projects/{id}/papers/search-preview", perm: "research:source", status: 200 },
  { method: "DELETE", path: "/api/v1/research/papers/{paper_id}", perm: "research:write", status: 204 },
  { method: "GET", path: "/api/v1/research/projects/{id}/citations", perm: "research:read", status: 200 },
  { method: "POST", path: "/api/v1/research/projects/{id}/citations", perm: "research:write", status: 201 },
  { method: "GET", path: "/api/v1/research/projects/{id}/notes", perm: "research:read", status: 200 },
  { method: "POST", path: "/api/v1/research/projects/{id}/notes", perm: "research:write", status: 201 },
  { method: "PATCH", path: "/api/v1/research/notes/{note_id}", perm: "research:write", status: 200 },
  { method: "DELETE", path: "/api/v1/research/notes/{note_id}", perm: "research:write", status: 204 },
  { method: "POST", path: "/api/v1/research/projects/{id}/compare", perm: "research:read", status: 200 },
  { method: "GET", path: "/api/v1/research/projects/{id}/hypotheses", perm: "research:read", status: 200 },
  { method: "POST", path: "/api/v1/research/projects/{id}/hypotheses", perm: "research:write", status: 201 },
  { method: "POST", path: "/api/v1/research/hypotheses/{hid}/status", perm: "research:write", status: 200 },
  { method: "POST", path: "/api/v1/research/projects/{id}/review-request", perm: "research:write", status: 201 },
  { method: "POST", path: "/api/v1/research/reports", perm: "research:report", status: 201 },
  { method: "GET", path: "/api/v1/research/reports", perm: "research:read", status: 200 },
  { method: "GET", path: "/api/v1/research/reports/{id}", perm: "research:read", status: 200 },
  { method: "GET", path: "/api/v1/research/reports/{id}/export", perm: "research:report", status: 200 },
  { method: "POST", path: "/api/v1/research/reports/{id}/check-citations", perm: "research:report", status: 200 },
  { method: "DELETE", path: "/api/v1/research/reports/{id}", perm: "research:report", status: 204 },
  { method: "POST", path: "/api/v1/documents", perm: "documents:write", status: 202 },
  { method: "GET", path: "/api/v1/documents", perm: "documents:read", status: 200 },
  { method: "POST", path: "/api/v1/documents/search", perm: "documents:read", status: 200 },
  { method: "GET", path: "/api/v1/documents/{id}", perm: "documents:read", status: 200 },
  { method: "GET", path: "/api/v1/documents/{id}/chunks", perm: "documents:read", status: 200 },
  { method: "POST", path: "/api/v1/documents/{id}/reingest", perm: "documents:write", status: 202 },
  { method: "DELETE", path: "/api/v1/documents/{id}", perm: "documents:write", status: 204 },
  { method: "GET", path: "/api/v1/knowledge-graph/entities", perm: "knowledge:read", status: 200 },
  { method: "POST", path: "/api/v1/knowledge-graph/entities", perm: "knowledge:write", status: 201 },
  { method: "GET", path: "/api/v1/knowledge-graph/entities/{id}", perm: "knowledge:read", status: 200 },
  { method: "PATCH", path: "/api/v1/knowledge-graph/entities/{id}", perm: "knowledge:write", status: 200 },
  { method: "DELETE", path: "/api/v1/knowledge-graph/entities/{id}", perm: "knowledge:write", status: 204 },
  { method: "GET", path: "/api/v1/knowledge-graph/entities/{id}/neighbourhood", perm: "knowledge:read", status: 200 },
  { method: "GET", path: "/api/v1/knowledge-graph/relationships", perm: "knowledge:read", status: 200 },
  { method: "POST", path: "/api/v1/knowledge-graph/relationships", perm: "knowledge:write", status: 201 },
  { method: "DELETE", path: "/api/v1/knowledge-graph/relationships/{id}", perm: "knowledge:write", status: 204 },
  { method: "GET", path: "/api/v1/knowledge-graph/path", perm: "knowledge:read", status: 200 },
  { method: "POST", path: "/api/v1/knowledge-graph/extract", perm: "knowledge:write", status: 200 },
  { method: "GET", path: "/api/v1/knowledge-graph/export", perm: "knowledge:read", status: 200 },
  { method: "GET", path: "/api/v1/knowledge-graph/stats", perm: "knowledge:read", status: 200 },
  { method: "GET", path: "/api/v1/knowledge-graph/backends", perm: "knowledge:read", status: 200 },
  { method: "POST", path: "/api/v1/consolidation/runs", perm: "consolidation:manage", status: 202 },
  { method: "GET", path: "/api/v1/consolidation/runs", perm: "consolidation:read", status: 200 },
  { method: "GET", path: "/api/v1/consolidation/runs/{id}", perm: "consolidation:read", status: 200 },
  { method: "GET", path: "/api/v1/consolidation/duplicates", perm: "consolidation:read", status: 200 },
  { method: "POST", path: "/api/v1/consolidation/duplicates/{id}/decision", perm: "consolidation:manage", status: 200 },
  { method: "GET", path: "/api/v1/consolidation/contradictions", perm: "consolidation:read", status: 200 },
  { method: "POST", path: "/api/v1/consolidation/contradictions/{id}/resolve", perm: "consolidation:manage", status: 200 },
  { method: "GET", path: "/api/v1/consolidation/poison-review", perm: "consolidation:read", status: 200 },
  { method: "POST", path: "/api/v1/consolidation/poison-review/{id}/decision", perm: "consolidation:manage", status: 200 },
  { method: "GET", path: "/api/v1/consolidation/records/{record_id}/versions", perm: "consolidation:read", status: 200 },
  { method: "POST", path: "/api/v1/learning/validation/candidates", perm: "learning:review", status: 201 },
  { method: "GET", path: "/api/v1/learning/validation/candidates", perm: "learning:read", status: 200 },
  { method: "GET", path: "/api/v1/learning/validation/candidates/{id}", perm: "learning:read", status: 200 },
  { method: "GET", path: "/api/v1/learning/validation/stats", perm: "learning:read", status: 200 },
  { method: "GET", path: "/api/v1/learning/validation/policy", perm: "learning:read", status: 200 },
  { method: "PUT", path: "/api/v1/learning/validation/policy", perm: "learning:manage", status: 200 },
  { method: "POST", path: "/api/v1/learning/validation/leakage-check", perm: "learning:review", status: 200 },
  { method: "POST", path: "/api/v1/learning/validation/split", perm: "learning:review", status: 200 },
  { method: "GET", path: "/api/v1/learning/jobs", perm: "learning:read", status: 200 },
  { method: "POST", path: "/api/v1/learning/jobs", perm: "learning:manage", status: 201 },
  { method: "GET", path: "/api/v1/learning/jobs/{id}", perm: "learning:read", status: 200 },
  { method: "PATCH", path: "/api/v1/learning/jobs/{id}", perm: "learning:manage", status: 200 },
  { method: "DELETE", path: "/api/v1/learning/jobs/{id}", perm: "learning:manage", status: 204 },
  { method: "POST", path: "/api/v1/learning/jobs/{id}/pause", perm: "learning:manage", status: 200 },
  { method: "POST", path: "/api/v1/learning/jobs/{id}/resume", perm: "learning:manage", status: 200 },
  { method: "POST", path: "/api/v1/learning/jobs/{id}/run-now", perm: "learning:run", status: 202 },
  { method: "GET", path: "/api/v1/learning/jobs/{id}/runs", perm: "learning:read", status: 200 },
  { method: "GET", path: "/api/v1/learning/runs", perm: "learning:read", status: 200 },
  { method: "GET", path: "/api/v1/learning/workflows", perm: "learning:read", status: 200 },
  { method: "GET", path: "/api/v1/learning/scheduler", perm: "learning:read", status: 200 },
  { method: "POST", path: "/api/v1/learning/reports", perm: "learning:run", status: 201 },
  { method: "GET", path: "/api/v1/learning/reports", perm: "learning:read", status: 200 },
  { method: "GET", path: "/api/v1/learning/reports/{id}", perm: "learning:read", status: 200 },
  { method: "GET", path: "/api/v1/learning/reports/{id}/export", perm: "learning:read", status: 200 },
  { method: "GET", path: "/api/v1/eval/suites", perm: "eval:read", status: 200 },
  { method: "POST", path: "/api/v1/eval/suites/reload", perm: "eval:manage", status: 200 },
  { method: "POST", path: "/api/v1/eval/runs", perm: "eval:run", status: 202 },
  { method: "GET", path: "/api/v1/eval/runs", perm: "eval:read", status: 200 },
  { method: "GET", path: "/api/v1/eval/runs/{id}", perm: "eval:read", status: 200 },
  { method: "GET", path: "/api/v1/eval/runs/{id}/items", perm: "eval:read", status: 200 },
  { method: "POST", path: "/api/v1/eval/runs/{id}/cancel", perm: "eval:run", status: 200 },
  { method: "POST", path: "/api/v1/eval/compare", perm: "eval:read", status: 200 },
  { method: "POST", path: "/api/v1/eval/baselines", perm: "eval:manage", status: 201 },
  { method: "GET", path: "/api/v1/eval/baselines", perm: "eval:read", status: 200 },
  { method: "POST", path: "/api/v1/eval/gate", perm: "eval:run", status: 200 },
  { method: "GET", path: "/api/v1/evolution/observations", perm: "evolution:read", status: 200 },
  { method: "POST", path: "/api/v1/evolution/observations/scan", perm: "evolution:propose", status: 200 },
  { method: "GET", path: "/api/v1/evolution/proposals", perm: "evolution:read", status: 200 },
  { method: "POST", path: "/api/v1/evolution/proposals", perm: "evolution:propose", status: 201 },
  { method: "GET", path: "/api/v1/evolution/proposals/{id}", perm: "evolution:read", status: 200 },
  { method: "POST", path: "/api/v1/evolution/proposals/{id}/advance", perm: "evolution:propose", status: 200 },
  { method: "POST", path: "/api/v1/evolution/proposals/{id}/experiment", perm: "evolution:propose", status: 202 },
  { method: "POST", path: "/api/v1/evolution/proposals/{id}/sandbox", perm: "evolution:propose", status: 201 },
  { method: "POST", path: "/api/v1/evolution/proposals/{id}/security-review", perm: "evolution:review", status: 200 },
  { method: "POST", path: "/api/v1/evolution/proposals/{id}/approve", perm: "evolution:approve", status: 200 },
  { method: "POST", path: "/api/v1/evolution/proposals/{id}/reject", perm: "evolution:review", status: 200 },
  { method: "GET", path: "/api/v1/evolution/proposals/{id}/evidence", perm: "evolution:read", status: 200 },
  { method: "POST", path: "/api/v1/evolution/releases", perm: "evolution:release", status: 201 },
  { method: "GET", path: "/api/v1/evolution/releases", perm: "evolution:read", status: 200 },
  { method: "GET", path: "/api/v1/evolution/releases/{id}", perm: "evolution:read", status: 200 },
  { method: "POST", path: "/api/v1/evolution/releases/{id}/advance", perm: "evolution:release", status: 200 },
  { method: "POST", path: "/api/v1/evolution/releases/{id}/rollback", perm: "evolution:rollback", status: 200 },
  { method: "GET", path: "/api/v1/evolution/releases/{id}/monitor", perm: "evolution:read", status: 200 },
  { method: "POST", path: "/api/v1/evolution/releases/{id}/check", perm: "evolution:release", status: 200 },
  { method: "GET", path: "/api/v1/evolution/releases/{id}/events", perm: "evolution:read", status: 200 },
  { method: "GET", path: "/api/v1/evolution/config", perm: "evolution:read", status: 200 },
  { method: "GET", path: "/api/v1/evolution/config/history", perm: "evolution:read", status: 200 },
  { method: "GET", path: "/api/v1/training/trainers", perm: "training:read", status: 200 },
  { method: "POST", path: "/api/v1/training/datasets", perm: "training:run", status: 201 },
  { method: "GET", path: "/api/v1/training/datasets", perm: "training:read", status: 200 },
  { method: "GET", path: "/api/v1/training/datasets/{id}", perm: "training:read", status: 200 },
  { method: "POST", path: "/api/v1/training/datasets/{id}/split", perm: "training:run", status: 200 },
  { method: "POST", path: "/api/v1/training/jobs", perm: "training:run", status: 202 },
  { method: "GET", path: "/api/v1/training/jobs", perm: "training:read", status: 200 },
  { method: "GET", path: "/api/v1/training/jobs/{id}", perm: "training:read", status: 200 },
  { method: "GET", path: "/api/v1/training/jobs/{id}/checkpoints", perm: "training:read", status: 200 },
  { method: "POST", path: "/api/v1/training/jobs/{id}/cancel", perm: "training:run", status: 200 },
  { method: "GET", path: "/api/v1/training/models", perm: "training:read", status: 200 },
  { method: "GET", path: "/api/v1/training/models/{id}", perm: "training:read", status: 200 },
  { method: "POST", path: "/api/v1/training/models/{id}/stage", perm: "training:manage", status: 200 },
  { method: "POST", path: "/api/v1/training/models/{id}/compare", perm: "training:read", status: 200 },
  { method: "POST", path: "/api/v1/training/models/{id}/regression-test", perm: "training:manage", status: 200 },
  { method: "POST", path: "/api/v1/training/models/{id}/rollback", perm: "training:manage", status: 200 },
  { method: "POST", path: "/api/v1/experiments", perm: "experiments:write", status: 201 },
  { method: "GET", path: "/api/v1/experiments", perm: "experiments:read", status: 200 },
  { method: "GET", path: "/api/v1/experiments/progress", perm: "experiments:read", status: 200 },
  { method: "GET", path: "/api/v1/experiments/datasets", perm: "experiments:read", status: 200 },
  { method: "POST", path: "/api/v1/experiments/datasets", perm: "experiments:write", status: 201 },
  { method: "GET", path: "/api/v1/experiments/datasets/{id}/versions", perm: "experiments:read", status: 200 },
  { method: "POST", path: "/api/v1/experiments/datasets/{id}/versions", perm: "experiments:write", status: 201 },
  { method: "GET", path: "/api/v1/experiments/runs/{run_id}", perm: "experiments:read", status: 200 },
  { method: "GET", path: "/api/v1/experiments/runs/{run_id}/reproduction", perm: "experiments:read", status: 200 },
  { method: "GET", path: "/api/v1/experiments/{id}", perm: "experiments:read", status: 200 },
  { method: "PATCH", path: "/api/v1/experiments/{id}", perm: "experiments:write", status: 200 },
  { method: "POST", path: "/api/v1/experiments/{id}/runs", perm: "experiments:run", status: 202 },
  { method: "GET", path: "/api/v1/experiments/{id}/runs", perm: "experiments:read", status: 200 },
  { method: "POST", path: "/api/v1/experiments/{id}/complete", perm: "experiments:run", status: 200 },
  { method: "POST", path: "/api/v1/experiments/{id}/reproduce", perm: "experiments:run", status: 202 },
  { method: "POST", path: "/api/v1/discovery/projects", perm: "discovery:run", status: 201 },
  { method: "GET", path: "/api/v1/discovery/projects", perm: "discovery:read", status: 200 },
  { method: "GET", path: "/api/v1/discovery/projects/{id}", perm: "discovery:read", status: 200 },
  { method: "GET", path: "/api/v1/discovery/projects/{id}/stages", perm: "discovery:read", status: 200 },
  { method: "GET", path: "/api/v1/discovery/projects/{id}/findings", perm: "discovery:read", status: 200 },
  { method: "POST", path: "/api/v1/discovery/projects/{id}/gates/{stage}/decide", perm: "discovery:review", status: 200 },
  { method: "POST", path: "/api/v1/discovery/projects/{id}/cancel", perm: "discovery:run", status: 200 },
  { method: "GET", path: "/api/v1/sandbox/capabilities", perm: "sandbox:read", status: 200 },
  { method: "POST", path: "/api/v1/sandbox/analyze", perm: "sandbox:run", status: 200 },
  { method: "POST", path: "/api/v1/sandbox/runs", perm: "sandbox:run", status: 201 },
  { method: "GET", path: "/api/v1/sandbox/runs", perm: "sandbox:read", status: 200 },
  { method: "GET", path: "/api/v1/sandbox/runs/{id}", perm: "sandbox:read", status: 200 },
  { method: "GET", path: "/api/v1/sandbox/runs/{id}/artifacts", perm: "sandbox:read", status: 200 },
  { method: "GET", path: "/api/v1/sandbox/runs/{id}/artifacts/{name}", perm: "sandbox:read", status: 200 },
  { method: "DELETE", path: "/api/v1/sandbox/runs/{id}", perm: "sandbox:manage", status: 204 },
  { method: "GET", path: "/api/v1/simulation/status", perm: "sim:read", status: 200 },
  { method: "POST", path: "/api/v1/simulation/scenarios", perm: "sim:run", status: 201 },
  { method: "GET", path: "/api/v1/simulation/scenarios", perm: "sim:read", status: 200 },
  { method: "POST", path: "/api/v1/simulation/scenarios/validate", perm: "sim:read", status: 200 },
  { method: "GET", path: "/api/v1/simulation/scenarios/{id}", perm: "sim:read", status: 200 },
  { method: "PATCH", path: "/api/v1/simulation/scenarios/{id}", perm: "sim:run", status: 200 },
  { method: "DELETE", path: "/api/v1/simulation/scenarios/{id}", perm: "sim:manage", status: 204 },
  { method: "POST", path: "/api/v1/simulation/scenarios/{id}/runs", perm: "sim:run", status: 201 },
  { method: "GET", path: "/api/v1/simulation/runs", perm: "sim:read", status: 200 },
  { method: "POST", path: "/api/v1/simulation/runs/compare", perm: "sim:read", status: 200 },
  { method: "GET", path: "/api/v1/simulation/runs/{id}", perm: "sim:read", status: 200 },
  { method: "GET", path: "/api/v1/simulation/runs/{id}/series", perm: "sim:read", status: 200 },
  { method: "GET", path: "/api/v1/simulation/runs/{id}/export", perm: "sim:read", status: 200 },
  { method: "GET", path: "/api/v1/simulation/domains", perm: "sim:read", status: 200 },
  { method: "GET", path: "/api/v1/simulation/domains/{name}", perm: "sim:read", status: 200 },
  { method: "POST", path: "/api/v1/innovation/ideas", perm: "innovation:write", status: 201 },
  { method: "GET", path: "/api/v1/innovation/ideas", perm: "innovation:read", status: 200 },
  { method: "GET", path: "/api/v1/innovation/ideas/{id}", perm: "innovation:read", status: 200 },
  { method: "POST", path: "/api/v1/innovation/ideas/{id}/advance", perm: "innovation:write", status: 200 },
  { method: "POST", path: "/api/v1/innovation/ideas/{id}/artifacts", perm: "innovation:write", status: 201 },
  { method: "GET", path: "/api/v1/innovation/ideas/{id}/artifacts", perm: "innovation:read", status: 200 },
  { method: "GET", path: "/api/v1/innovation/artifacts/{artifact_id}/content", perm: "innovation:read", status: 200 },
  { method: "POST", path: "/api/v1/innovation/ideas/{id}/prototype-run", perm: "innovation:write", status: 201 },
  { method: "POST", path: "/api/v1/innovation/ideas/{id}/review", perm: "innovation:approve", status: 200 },
  { method: "GET", path: "/api/v1/innovation/ideas/{id}/release-record", perm: "innovation:read", status: 200 },
  { method: "GET", path: "/api/v1/quantum/capabilities", perm: "quantum:read", status: 200 },
  { method: "POST", path: "/api/v1/quantum/circuits", perm: "quantum:run", status: 201 },
  { method: "GET", path: "/api/v1/quantum/circuits", perm: "quantum:read", status: 200 },
  { method: "GET", path: "/api/v1/quantum/circuits/{id}", perm: "quantum:read", status: 200 },
  { method: "DELETE", path: "/api/v1/quantum/circuits/{id}", perm: "quantum:manage", status: 204 },
  { method: "POST", path: "/api/v1/quantum/jobs", perm: "quantum:run", status: 201 },
  { method: "GET", path: "/api/v1/quantum/jobs", perm: "quantum:read", status: 200 },
  { method: "GET", path: "/api/v1/quantum/jobs/{id}", perm: "quantum:read", status: 200 },
  { method: "POST", path: "/api/v1/quantum/jobs/{id}/cancel", perm: "quantum:run", status: 200 },
  { method: "GET", path: "/api/v1/quantum/providers", perm: "quantum:read", status: 200 },
  { method: "POST", path: "/api/v1/quantum/providers/crosscheck", perm: "quantum:run", status: 200 },
  { method: "GET", path: "/api/v1/quantum/providers/{name}/capabilities", perm: "quantum:read", status: 200 },
  { method: "POST", path: "/api/v1/quantum/vqe/demo", perm: "quantum:run", status: 200 },
  { method: "GET", path: "/api/v1/cognitive/self-assessment", perm: "cognitive:read", status: 200 },
  { method: "POST", path: "/api/v1/cognitive/uncertainty", perm: "cognitive:run", status: 200 },
  { method: "GET", path: "/api/v1/cognitive/calibration", perm: "cognitive:read", status: 200 },
  { method: "POST", path: "/api/v1/cognitive/knowledge-limits", perm: "cognitive:run", status: 200 },
  { method: "POST", path: "/api/v1/cognitive/trace-summary", perm: "cognitive:run", status: 200 },
  { method: "GET", path: "/api/v1/cognitive/errors", perm: "cognitive:read", status: 200 },
  { method: "GET", path: "/api/v1/cognitive/research-registry", perm: "cognitive:read", status: 200 },
  { method: "POST", path: "/api/v1/cognitive/research-registry", perm: "cognitive:run", status: 201 },
  { method: "GET", path: "/api/v1/robotics/adapters", perm: "robotics:read", status: 200 },
  { method: "GET", path: "/api/v1/robotics/profiles", perm: "robotics:read", status: 200 },
  { method: "POST", path: "/api/v1/robotics/profiles", perm: "robotics:manage", status: 201 },
  { method: "GET", path: "/api/v1/robotics/devices", perm: "robotics:read", status: 200 },
  { method: "POST", path: "/api/v1/robotics/devices", perm: "robotics:manage", status: 201 },
  { method: "GET", path: "/api/v1/robotics/devices/{id}", perm: "robotics:read", status: 200 },
  { method: "DELETE", path: "/api/v1/robotics/devices/{id}", perm: "robotics:manage", status: 204 },
  { method: "GET", path: "/api/v1/robotics/devices/{id}/state", perm: "robotics:read", status: 200 },
  { method: "POST", path: "/api/v1/robotics/devices/{id}/commands", perm: "robotics:actuate", status: 201 },
  { method: "GET", path: "/api/v1/robotics/devices/{id}/commands", perm: "robotics:read", status: 200 },
  { method: "GET", path: "/api/v1/auth/mfa", perm: null, status: 200 },
  { method: "POST", path: "/api/v1/auth/mfa/enroll", perm: null, status: 201 },
  { method: "POST", path: "/api/v1/auth/mfa/verify", perm: null, status: 200 },
  { method: "POST", path: "/api/v1/auth/mfa/disable", perm: null, status: 204 },
  { method: "POST", path: "/api/v1/auth/mfa/recovery-codes", perm: null, status: 200 },
  { method: "POST", path: "/api/v1/auth/password/forgot", perm: null, status: 202 },
  { method: "POST", path: "/api/v1/auth/password/reset", perm: null, status: 204 },
  { method: "GET", path: "/api/v1/auth/sessions", perm: null, status: 200 },
  { method: "DELETE", path: "/api/v1/auth/sessions/{id}", perm: null, status: 204 },
  { method: "GET", path: "/api/v1/users/{id}/sessions", perm: "users:manage", status: 200 },
  { method: "POST", path: "/api/v1/users/{id}/sessions/revoke-all", perm: "users:manage", status: 204 },
  { method: "GET", path: "/api/v1/auth/lockouts", perm: "users:manage", status: 200 },
  { method: "POST", path: "/api/v1/auth/lockouts/{id}/clear", perm: "users:manage", status: 204 },
  { method: "GET", path: "/api/v1/storage/status", perm: "storage:read", status: 200 },
  { method: "GET", path: "/api/v1/storage/objects", perm: "storage:read", status: 200 },
  { method: "POST", path: "/api/v1/storage/objects", perm: "storage:manage", status: 201 },
  { method: "POST", path: "/api/v1/storage/verify", perm: "storage:manage", status: 200 },
  { method: "GET", path: "/api/v1/storage/objects/{id}", perm: "storage:read", status: 200 },
  { method: "GET", path: "/api/v1/storage/objects/{id}/download", perm: "storage:read", status: 200 },
  { method: "DELETE", path: "/api/v1/storage/objects/{id}", perm: "storage:manage", status: 204 },
  { method: "GET", path: "/api/v1/notifications", perm: null, status: 200 },
  { method: "GET", path: "/api/v1/notifications/unread-count", perm: null, status: 200 },
  { method: "POST", path: "/api/v1/notifications/read-all", perm: null, status: 200 },
  { method: "GET", path: "/api/v1/notifications/preferences", perm: null, status: 200 },
  { method: "PUT", path: "/api/v1/notifications/preferences", perm: null, status: 200 },
  { method: "GET", path: "/api/v1/notifications/webhooks", perm: "notifications:manage", status: 200 },
  { method: "POST", path: "/api/v1/notifications/webhooks", perm: "notifications:manage", status: 201 },
  { method: "POST", path: "/api/v1/notifications/{id}/read", perm: null, status: 200 },
  { method: "DELETE", path: "/api/v1/notifications/webhooks/{id}", perm: "notifications:manage", status: 204 },
  { method: "POST", path: "/api/v1/notifications/webhooks/{id}/test", perm: "notifications:manage", status: 200 },
  { method: "GET", path: "/api/v1/telemetry/status", perm: "observability:read", status: 200 },
  { method: "GET", path: "/api/v1/telemetry/gpu", perm: "observability:read", status: 200 },
  { method: "GET", path: "/api/v1/telemetry/metrics", perm: "observability:read", status: 200 },
  { method: "GET", path: "/api/v1/hf/status", perm: "hf:read", status: 200 },
  { method: "GET", path: "/api/v1/hf/models/search", perm: "hf:read", status: 200 },
  { method: "GET", path: "/api/v1/hf/models/detail", perm: "hf:read", status: 200 },
  { method: "POST", path: "/api/v1/hf/download-plans", perm: "hf:manage", status: 201 },
  { method: "GET", path: "/api/v1/hf/download-plans", perm: "hf:read", status: 200 },
  { method: "POST", path: "/api/v1/hf/endpoints/check", perm: "hf:manage", status: 200 },
  { method: "GET", path: "/api/v1/rls/status", perm: "security:read", status: 200 },
  { method: "GET", path: "/api/v1/rls/script", perm: "security:manage", status: 200 },
  { method: "GET", path: "/api/v1/backups", perm: "backups:read", status: 200 },
  { method: "POST", path: "/api/v1/backups", perm: "backups:create", status: 201 },
  { method: "GET", path: "/api/v1/backups/retention", perm: "backups:read", status: 200 },
  { method: "PUT", path: "/api/v1/backups/retention", perm: "backups:manage", status: 200 },
  { method: "POST", path: "/api/v1/backups/rotate", perm: "backups:manage", status: 200 },
  { method: "GET", path: "/api/v1/backups/{id}", perm: "backups:read", status: 200 },
  { method: "POST", path: "/api/v1/backups/{id}/verify", perm: "backups:create", status: 200 },
  { method: "POST", path: "/api/v1/backups/{id}/restore", perm: "backups:restore", status: 200 },
  { method: "DELETE", path: "/api/v1/backups/{id}", perm: "backups:manage", status: 204 },
];
