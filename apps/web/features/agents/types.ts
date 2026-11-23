/** Mirrors backend/aurora/contracts/agent_*.py. Local to the agents page; follow the contract, never drift from it. */
import type { Maturity, RiskLevel } from "@/lib/api/types";

export type AgentStatus = "draft" | "enabled" | "disabled" | "retired";
export interface CollaborationRules {
  may_delegate_to: string[];
  may_receive_from: string[];
  max_delegation_depth: number;
  requires_review_on_conflict: boolean;
}
export interface AgentConfig {
  system_prompt: string;
  model_id: string | null;
  temperature: number;
  max_tokens: number;
  max_steps: number;
  max_tool_calls: number;
  timeout_seconds: number;
  extra: Record<string, unknown>;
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
  scopes: string[];
  tool_allowlist: string[];
  config: AgentConfig;
  collaboration: CollaborationRules;
  risk_ceiling: RiskLevel;
  builtin: boolean;
  created_at: string;
  updated_at: string;
}
export interface AgentCreate {
  key: string;
  name: string;
  description?: string;
  role?: string;
  template_key?: string | null;
  scopes: string[];
  tool_allowlist: string[];
  config: AgentConfig;
  collaboration: CollaborationRules;
  risk_ceiling: RiskLevel;
}
export interface AgentUpdate {
  name?: string;
  description?: string;
  role?: string;
  scopes?: string[];
  tool_allowlist?: string[];
  config?: AgentConfig;
  collaboration?: CollaborationRules;
  risk_ceiling?: RiskLevel;
  change_note?: string;
}
export interface AgentVersionOut {
  agent_id: string;
  version: number;
  snapshot: Record<string, unknown>;
  change_note: string | null;
  created_at: string;
}
export interface AgentTemplateOut {
  key: string;
  name: string;
  description: string;
  role: string;
  scopes: string[];
  tool_allowlist: string[];
  config: AgentConfig;
  collaboration: CollaborationRules;
  risk_ceiling: RiskLevel;
}
export interface ValidateOut { valid: boolean; errors: string[]; warnings: string[] }
export interface CollaborationRulesOut {
  rules: Record<string, CollaborationRules>;
  delegation_edges: [string, string][];
  cycles: string[][];
}
export interface RosterEntryOut {
  key: string;
  name: string;
  role: string;
  seeded: boolean;
  enabled: boolean;
  maturity: Maturity;
  handler: string;
  scopes: string[];
  tools: string[];
}
export interface SeedOut { created: string[]; existing: string[] }
export interface InvokeIn { input: string; context?: Record<string, unknown> }
export interface InvokeOut {
  agent_key: string;
  run_id: string;
  status: string;
  output: Record<string, unknown>;
  tool_calls: number;
  simulated: boolean;
  provider_label: string | null;
  error: string | null;
}
export type RunStatus = "pending" | "running" | "waiting_approval" | "succeeded" | "failed" | "cancelled" | "limit_exceeded";
export interface RunLimits { max_steps: number; max_tool_calls: number; max_depth: number; max_messages: number; max_seconds: number }
export interface AgentRunOut {
  id: string;
  goal: string;
  entry_agent: string;
  status: RunStatus;
  limits: RunLimits;
  counters: { steps: number; tool_calls: number; messages: number; max_depth_seen: number; failures: number };
  workflow_id: string | null;
  task_id: string | null;
  error: string | null;
  result: Record<string, unknown> | null;
  simulated: boolean;
  created_at: string;
  finished_at: string | null;
}
export interface AgentMessageOut {
  id: string;
  run_id: string;
  type: string;
  sender: string;
  recipient: string;
  content: string;
  depth: number;
  created_at: string;
  scan_verdict: string | null;
  untrusted: boolean;
}
export interface DelegationEdge {
  id: string;
  run_id: string;
  from_agent: string;
  to_agent: string;
  depth: number;
  status: string;
}
export interface DelegationGraphOut { run_id: string; nodes: string[]; edges: DelegationEdge[]; cycles_rejected: number }
export interface ConflictOut {
  id: string;
  run_id: string;
  topic: string;
  agents: string[];
  outputs: { agent?: string; output_hash?: string; summary?: string }[];
  status: "open" | "resolved" | "escalated";
  resolution: string | null;
  created_at: string;
}
export interface WorkflowCreate {
  goal: string;
  agents: string[];
  limits: RunLimits;
  require_plan_approval: boolean;
}
export interface WorkflowOut {
  id: string;
  run_id: string;
  task_id: string;
  goal: string;
  status: string;
  phase: string;
  step_count: number;
  max_steps: number;
  plan: Record<string, unknown>[] | null;
  result: Record<string, unknown> | null;
  pending_approval_id: string | null;
  simulated: boolean;
  checkpoint_count: number;
  created_at: string;
  finished_at: string | null;
}
export interface AgentStatsOut {
  agent_key: string;
  runs: number;
  successes: number;
  failures: number;
  reliability: number | null;
  accuracy: number | null;
  accuracy_n: number;
  avg_latency_ms: number | null;
  p95_latency_ms: number | null;
  cost_usd: number | null;
  total_tokens: number | null;
  tool_calls: number;
  collaboration_quality: number | null;
  delegations: number;
  conflicts: number;
  simulated_runs: number;
}
export interface AgentStatsList { since: string; until: string; items: AgentStatsOut[]; notes: string[] }
export interface CompareOut { rows: { metric: string; values: Record<string, number | null>; best: string | null }[]; notes: string[] }
export interface CollabSettingsOut { default_mode: string; per_domain: Record<string, string> }
export interface ModeOut { mode: string; label: string; description: string; ai_may_execute: boolean; approval_required: boolean; max_risk_for_auto: RiskLevel | null }
