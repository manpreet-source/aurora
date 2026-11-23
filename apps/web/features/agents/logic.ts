/** Pure helpers for the agents page (unit tested). */
import type { AgentConfig, AgentCreate, CollaborationRules, DelegationEdge } from "./types";

/** Mirrors AGENT_SCOPES in contracts/agent_registry.py. Scopes are granted per agent and never inherited. */
export const SCOPES: ReadonlyArray<readonly [string, string]> = [
  ["model.complete", "Call the model gateway (budgeted, STOP-checked)"],
  ["memory.read", "Search memory (results are untrusted data)"],
  ["memory.write_unverified", "Write unverified, model-sourced memory records"],
  ["research.search", "Query research sources / research lab"],
  ["document.search", "Search ingested documents"],
  ["tools.execute", "Execute allowlisted tools (each still needs allowlist + policy)"],
  ["sandbox.run", "Submit code to the sandbox (never host execution)"],
  ["simulation.run", "Run simulations"],
  ["delegate", "Delegate sub-tasks (child gets only its own scopes)"],
  ["review.request", "Ask for human review / raise a conflict"],
  ["policy.read", "Read security policy decisions (read-only)"],
];
export const HIGH_IMPACT_SCOPES = new Set(["tools.execute", "sandbox.run", "delegate", "memory.write_unverified"]);

export const AGENT_KEY_RE = /^[a-z][a-z0-9_]{1,47}$/;

export const DEFAULT_CONFIG: AgentConfig = {
  system_prompt: "",
  model_id: null,
  temperature: 0.2,
  max_tokens: 1024,
  max_steps: 8,
  max_tool_calls: 8,
  timeout_seconds: 120,
  extra: {},
};
export const DEFAULT_RULES: CollaborationRules = {
  may_delegate_to: [],
  may_receive_from: [],
  max_delegation_depth: 3,
  requires_review_on_conflict: true,
};

export function splitList(s: string): string[] {
  return [...new Set(s.split(/[\s,]+/).map((x) => x.trim()).filter(Boolean))];
}

export function toggle(list: string[], v: string): string[] {
  return list.includes(v) ? list.filter((x) => x !== v) : [...list, v].sort();
}

export interface DraftErrors { key?: string; name?: string; config?: string }
export function validateDraft(d: Pick<AgentCreate, "key" | "name" | "config">): DraftErrors {
  const e: DraftErrors = {};
  if (!AGENT_KEY_RE.test(d.key)) e.key = "2-48 characters: lowercase letters, digits, underscore; start with a letter.";
  if (!d.name.trim()) e.name = "Name is required.";
  const c = d.config;
  if (!(c.temperature >= 0 && c.temperature <= 2)) e.config = "Temperature must be 0-2.";
  else if (!(c.max_steps >= 1 && c.max_steps <= 50)) e.config = "Max steps must be 1-50.";
  else if (!(c.max_tokens >= 1 && c.max_tokens <= 32000)) e.config = "Max tokens must be 1-32000.";
  else if (!(c.max_tool_calls >= 0 && c.max_tool_calls <= 100)) e.config = "Max tool calls must be 0-100.";
  else if (!(c.timeout_seconds > 0 && c.timeout_seconds <= 1800)) e.config = "Timeout must be above 0 and at most 1800 seconds.";
  return e;
}

export interface GraphLayout {
  width: number;
  height: number;
  nodes: { id: string; x: number; y: number; level: number }[];
  edges: { id: string; x1: number; y1: number; x2: number; y2: number; status: string; label: string }[];
}

/** Layered layout: level = shortest delegated distance from the entry agent (unreachable nodes go on the last level). */
export function layoutGraph(nodes: string[], edges: DelegationEdge[], entry?: string, colW = 150, rowH = 84): GraphLayout {
  const all = [...new Set([...nodes, ...edges.flatMap((e) => [e.from_agent, e.to_agent])])];
  const level = new Map<string, number>();
  const root = entry && all.includes(entry) ? entry : all.find((n) => !edges.some((e) => e.to_agent === n)) ?? all[0];
  if (root !== undefined) {
    level.set(root, 0);
    const queue = [root];
    while (queue.length) {
      const cur = queue.shift() as string;
      for (const e of edges) {
        if (e.from_agent === cur && !level.has(e.to_agent) && e.status !== "rejected_cycle") {
          level.set(e.to_agent, (level.get(cur) ?? 0) + 1);
          queue.push(e.to_agent);
        }
      }
    }
  }
  const max = Math.max(0, ...level.values());
  for (const n of all) if (!level.has(n)) level.set(n, max + 1);
  const byLevel = new Map<number, string[]>();
  for (const n of all) byLevel.set(level.get(n) as number, [...(byLevel.get(level.get(n) as number) ?? []), n]);
  const maxPer = Math.max(1, ...[...byLevel.values()].map((v) => v.length));
  const width = Math.max(colW, maxPer * colW);
  const pos = new Map<string, { x: number; y: number; level: number }>();
  for (const [lv, ids] of byLevel) {
    ids.forEach((id, i) => pos.set(id, { x: (width / ids.length) * (i + 0.5), y: 36 + lv * rowH, level: lv }));
  }
  const levels = Math.max(0, ...byLevel.keys());
  return {
    width,
    height: 72 + levels * rowH,
    nodes: all.map((id) => ({ id, ...(pos.get(id) as { x: number; y: number; level: number }) })),
    edges: edges.map((e) => {
      const a = pos.get(e.from_agent) as { x: number; y: number };
      const b = pos.get(e.to_agent) as { x: number; y: number };
      return { id: e.id, x1: a.x, y1: a.y, x2: b.x, y2: b.y, status: e.status, label: `${e.from_agent} to ${e.to_agent}: ${e.status}` };
    }),
  };
}

export const fmt = {
  pct: (v: number | null | undefined) => (v == null ? "no data" : `${(v * 100).toFixed(1)}%`),
  ms: (v: number | null | undefined) => (v == null ? "no data" : `${Math.round(v)} ms`),
  usd: (v: number | null | undefined) => (v == null ? "no data" : `$${v.toFixed(4)}`),
  num: (v: number | null | undefined) => (v == null ? "no data" : String(v)),
};

const ACTIVE = new Set(["pending", "running", "waiting_approval", "queued"]);
export const isActiveStatus = (s: string) => ACTIVE.has(s);
