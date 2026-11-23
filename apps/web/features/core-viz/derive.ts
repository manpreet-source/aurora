/**
 * Pure derivation of the Core visual model from GET /api/v1/overview/state.
 * Nothing here invents data: every node/label is a direct function of the response.
 * Types are structural subsets of contracts/system.py `OverviewState`.
 */

export interface OverviewStateLike {
  generated_at: string;
  system: { status: "ok" | "degraded" | "down"; version: string };
  tasks?: { counts_by_status: Record<string, number>; running: number } | null;
  conversations?: { total: number; last_activity_at?: string | null } | null;
  memory?: {
    records: number;
    unverified: number;
    quarantined: number;
    duplicates_open?: number;
    contradictions_open?: number;
    embedding_model?: string;
    neural_embeddings?: boolean;
  } | null;
  /** Phase 2-9 sections are OPTIONAL: absent means the backend module is not loaded. */
  agents?: { defined: number; enabled: number; runs_24h: number; running: number; failed_24h: number } | null;
  research?: {
    projects: number;
    papers: number;
    hypotheses: number;
    aurora_generated_hypotheses: number;
    reports: number;
    sources_live_verified: number;
  } | null;
  knowledge_graph?: { entities: number; relationships: number } | null;
  learning?: {
    jobs: number;
    active_jobs: number;
    runs_24h: number;
    failed_24h: number;
    records_rejected_24h: number;
    last_run_at?: string | null;
  } | null;
  simulation?: { scenarios: number; runs_24h: number; mode: "simulation" } | null;
  models?: {
    providers_total: number;
    providers_healthy: number;
    models_enabled: number;
    circuits_open: number;
    simulated_only: boolean;
  } | null;
  security?: { stop_active: boolean; pending_approvals: number; blocked_24h: number; findings_24h: number } | null;
  compute?: { cpu_percent: number; ram_percent: number; accelerator: string; active_leases: number } | null;
  budgets?: { tokens_used_today: number; cost_usd_today: number; budgets_at_risk: number } | null;
  audit?: { chain_valid: boolean | null; events_total: number } | null;
  integrations?: { connected: number; not_configured: number; unavailable: number; degraded_or_error: number } | null;
  unavailable?: string[];
}

export type NodeState = "unavailable" | "idle" | "ok" | "active" | "attention";

export interface CoreNode {
  id: string;
  label: string;
  state: NodeState;
  metric: string;
  details: string[];
  href: string;
}

export interface CoreModel {
  headline: string;
  /** True only when the backend reports running tasks. Drives the only animation. */
  working: boolean;
  systemStatus: "ok" | "degraded" | "down";
  nodes: CoreNode[];
}

const UNAVAILABLE = "Unavailable: the backend did not report this section.";
const NOT_LOADED = "Not loaded: the backend module for this section is not installed or enabled.";

const n = (v: number) => v.toLocaleString("en-US");

function unavailable(id: string, label: string, href: string, notLoaded = false): CoreNode {
  return { id, label, state: "unavailable", metric: notLoaded ? "not loaded" : "unavailable", details: [notLoaded ? NOT_LOADED : UNAVAILABLE], href };
}

export function deriveCore(s: OverviewStateLike): CoreModel {
  const nodes: CoreNode[] = [];

  const t = s.tasks;
  nodes.push(
    t
      ? {
          id: "tasks", label: "Tasks", href: "/task-history",
          state: t.running > 0 ? "active" : "idle",
          metric: t.running > 0 ? `${n(t.running)} running` : "none running",
          details: Object.entries(t.counts_by_status).sort(([a], [b]) => a.localeCompare(b)).map(([k, v]) => `${k}: ${n(v)}`),
        }
      : unavailable("tasks", "Tasks", "/task-history"),
  );

  const c = s.conversations;
  nodes.push(
    c
      ? {
          id: "conversations", label: "Chat", href: "/chat",
          state: c.total > 0 ? "ok" : "idle",
          metric: `${n(c.total)} conversations`,
          details: [c.last_activity_at ? `Last activity: ${c.last_activity_at}` : "No activity recorded"],
        }
      : unavailable("conversations", "Chat", "/chat"),
  );

  const m = s.memory;
  nodes.push(
    m
      ? {
          id: "memory", label: "Memory", href: "/knowledge",
          state: m.quarantined > 0 ? "attention" : m.records > 0 ? "ok" : "idle",
          metric: `${n(m.records)} records`,
          details: [
            `Unverified: ${n(m.unverified)}`,
            `Quarantined: ${n(m.quarantined)}`,
            ...(m.duplicates_open != null ? [`Open duplicates: ${n(m.duplicates_open)}`] : []),
            ...(m.contradictions_open != null ? [`Open contradictions: ${n(m.contradictions_open)}`] : []),
            ...(s.knowledge_graph ? [`Graph: ${n(s.knowledge_graph.entities)} entities, ${n(s.knowledge_graph.relationships)} relationships`] : []),
            ...(m.embedding_model ? [`Embeddings: ${m.embedding_model}${m.neural_embeddings === false ? " (not neural)" : ""}`] : []),
          ],
        }
      : unavailable("memory", "Memory", "/knowledge"),
  );

  const mo = s.models;
  nodes.push(
    mo
      ? {
          id: "models", label: "Models", href: "/models",
          state: mo.simulated_only || mo.circuits_open > 0 || mo.providers_healthy === 0 ? "attention" : "ok",
          metric: `${n(mo.providers_healthy)}/${n(mo.providers_total)} providers healthy`,
          details: [
            `Enabled models: ${n(mo.models_enabled)}`,
            `Open circuits: ${n(mo.circuits_open)}`,
            ...(mo.simulated_only ? ["Only the simulated fallback is usable: outputs are not from a real model."] : []),
          ],
        }
      : unavailable("models", "Models", "/models"),
  );

  const se = s.security;
  nodes.push(
    se
      ? {
          id: "security", label: "Security", href: "/security",
          state: se.stop_active || se.pending_approvals > 0 ? "attention" : "ok",
          metric: se.stop_active ? "STOP engaged" : `${n(se.pending_approvals)} pending approvals`,
          details: [`Blocked (24h): ${n(se.blocked_24h)}`, `Findings (24h): ${n(se.findings_24h)}`],
        }
      : unavailable("security", "Security", "/security"),
  );

  const co = s.compute;
  nodes.push(
    co
      ? {
          id: "compute", label: "Compute", href: "/settings",
          state: "ok",
          metric: `CPU ${co.cpu_percent.toFixed(0)}%`,
          details: [`RAM: ${co.ram_percent.toFixed(0)}%`, `Accelerator: ${co.accelerator}`, `Active leases: ${n(co.active_leases)}`],
        }
      : unavailable("compute", "Compute", "/settings"),
  );

  const b = s.budgets;
  nodes.push(
    b
      ? {
          id: "budgets", label: "Budgets", href: "/analytics",
          state: b.budgets_at_risk > 0 ? "attention" : "ok",
          metric: `${n(b.tokens_used_today)} tokens today`,
          details: [`Cost today: $${b.cost_usd_today.toFixed(4)}`, `Budgets at risk: ${n(b.budgets_at_risk)}`],
        }
      : unavailable("budgets", "Budgets", "/analytics"),
  );

  const a = s.audit;
  nodes.push(
    a
      ? {
          id: "audit", label: "Audit", href: "/security",
          state: a.chain_valid === false ? "attention" : a.chain_valid === true ? "ok" : "idle",
          metric: a.chain_valid === false ? "chain INVALID" : a.chain_valid === true ? "chain valid" : "chain not checked",
          details: [`Events: ${n(a.events_total)}`],
        }
      : unavailable("audit", "Audit", "/security"),
  );

  const i = s.integrations;
  nodes.push(
    i
      ? {
          id: "integrations", label: "Integrations", href: "/settings",
          state: i.degraded_or_error > 0 ? "attention" : i.connected > 0 ? "ok" : "idle",
          metric: `${n(i.connected)} connected`,
          details: [
            `Not configured: ${n(i.not_configured)}`,
            `Unavailable: ${n(i.unavailable)}`,
            `Degraded or error: ${n(i.degraded_or_error)}`,
          ],
        }
      : unavailable("integrations", "Integrations", "/settings"),
  );

  const ag = s.agents;
  nodes.push(
    ag
      ? {
          id: "agents", label: "Agents", href: "/agents",
          state: ag.failed_24h > 0 ? "attention" : ag.running > 0 ? "active" : ag.defined > 0 ? "ok" : "idle",
          metric: ag.running > 0 ? `${n(ag.running)} running` : `${n(ag.enabled)}/${n(ag.defined)} enabled`,
          details: [`Runs (24h): ${n(ag.runs_24h)}`, `Failed (24h): ${n(ag.failed_24h)}`],
        }
      : unavailable("agents", "Agents", "/agents", true),
  );

  const re = s.research;
  nodes.push(
    re
      ? {
          id: "research", label: "Research", href: "/research",
          state: re.projects > 0 ? "ok" : "idle",
          metric: `${n(re.projects)} projects`,
          details: [
            `Papers stored: ${n(re.papers)}`,
            `Hypotheses: ${n(re.hypotheses)} (${n(re.aurora_generated_hypotheses)} generated by Aurora, unvalidated)`,
            `Reports: ${n(re.reports)}`,
            re.sources_live_verified > 0 ? `Live sources verified: ${n(re.sources_live_verified)}` : "Live sources: not verified",
          ],
        }
      : unavailable("research", "Research", "/research", true),
  );

  const le = s.learning;
  nodes.push(
    le
      ? {
          id: "learning", label: "Learning", href: "/learning",
          state: le.failed_24h > 0 ? "attention" : le.active_jobs > 0 ? "active" : le.jobs > 0 ? "ok" : "idle",
          metric: le.active_jobs > 0 ? `${n(le.active_jobs)} active jobs` : `${n(le.jobs)} jobs`,
          details: [
            `Runs (24h): ${n(le.runs_24h)}`,
            `Failed (24h): ${n(le.failed_24h)}`,
            `Records rejected (24h): ${n(le.records_rejected_24h)}`,
            le.last_run_at ? `Last run: ${le.last_run_at}` : "No run recorded",
            "Learning stores records; it does not change model weights.",
          ],
        }
      : unavailable("learning", "Learning", "/learning", true),
  );

  const si = s.simulation;
  nodes.push(
    si
      ? {
          id: "simulation", label: "Simulation", href: "/simulator",
          state: si.runs_24h > 0 ? "active" : si.scenarios > 0 ? "ok" : "idle",
          metric: `${n(si.scenarios)} scenarios`,
          details: [`Runs (24h): ${n(si.runs_24h)}`, "Simulation mode: results are not real-world measurements."],
        }
      : unavailable("simulation", "Simulation", "/simulator", true),
  );

  const running = (s.tasks?.running ?? 0) + (s.agents?.running ?? 0);
  const working = running > 0;
  const headline = working
    ? `${n(running)} task${running === 1 ? "" : "s"} or agent run${running === 1 ? "" : "s"} active`
    : s.system.status === "ok"
      ? "Idle: nothing running"
      : `Idle: system ${s.system.status}`;

  return { headline, working, systemStatus: s.system.status, nodes };
}

/** Position of node i of total on a circle (viewBox units), starting at top, clockwise. */
export function nodePosition(i: number, total: number, cx: number, cy: number, r: number): { x: number; y: number } {
  const a = -Math.PI / 2 + (2 * Math.PI * i) / Math.max(total, 1);
  return { x: +(cx + r * Math.cos(a)).toFixed(2), y: +(cy + r * Math.sin(a)).toFixed(2) };
}
