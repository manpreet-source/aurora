/** Local mirrors of the agent_roster / research_sources / tools / security contracts used by the chat page. */
import type { ApprovalOut } from "@/lib/api/types";

export interface RosterEntry {
  key: string;
  name: string;
  role: string;
  seeded: boolean;
  enabled: boolean;
  maturity: string;
  scopes: string[];
  tools: string[];
}
export interface InvokeIn {
  input: string;
  context?: Record<string, unknown>;
  model_id?: string | null;
}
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
export interface AgentRun {
  id: string;
  goal: string;
  entry_agent: string;
  status: string;
  counters: Record<string, number>;
  error: string | null;
  simulated: boolean;
  created_at: string;
  finished_at: string | null;
}
export interface ToolExecution {
  id: string;
  tool: string;
  agent_key: string | null;
  status: string;
  risk_level: string;
  duration_ms: number;
  args_preview: Record<string, unknown>;
  output_preview: string | null;
  error: string | null;
  created_at: string;
}
export interface SourceHealth {
  source: string;
  availability: string;
  live_verified: boolean;
  detail: string;
}
/** One cited evidence item returned by the researcher agent (`Evidence.public()`). */
export interface Citation {
  id: string;
  kind: string;
  title: string;
  ref: string | null;
  source?: string;
  external_id?: string;
  doi?: string | null;
  url?: string | null;
  authors?: string[];
  license?: string | null;
  attribution?: string;
}
export interface AgentTurn {
  id: string;
  agentKey: string;
  agentName: string;
  input: string;
  research: boolean;
  createdAt: string;
  state: "running" | "done" | "error" | "approval_required";
  out: InvokeOut | null;
  error: string | null;
  requestId: string | null;
  approvalId: string | null;
  run: AgentRun | null;
  executions: ToolExecution[] | null;
  timelineError: string | null;
}
export type { ApprovalOut };

export function asCitations(v: unknown): Citation[] {
  return Array.isArray(v) ? (v.filter((x) => x && typeof x === "object" && typeof (x as Citation).id === "string") as Citation[]) : [];
}
export function asStrings(v: unknown): string[] {
  return Array.isArray(v) ? v.filter((x): x is string => typeof x === "string") : [];
}
/** Only http(s) links are rendered as anchors; anything else stays plain text. */
export function safeUrl(u: string | null | undefined): string | null {
  if (!u) return null;
  try {
    const p = new URL(u);
    return p.protocol === "https:" || p.protocol === "http:" ? p.href : null;
  } catch {
    return null;
  }
}
