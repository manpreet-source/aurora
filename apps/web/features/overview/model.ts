import type { Maturity, ModuleStatusOut, OverviewState } from "@/lib/api/types";

/** Optional Phase 2-9 sections (absent from the JSON when the backend module is not loaded). */
export interface OptionalSections {
  agents?: { defined: number; enabled: number; runs_24h: number; running: number; failed_24h: number };
  research?: { projects: number; papers: number; hypotheses: number; aurora_generated_hypotheses: number; reports: number; sources_live_verified: number };
  knowledge_graph?: { entities: number; relationships: number };
  learning?: { jobs: number; active_jobs: number; runs_24h: number; failed_24h: number; records_rejected_24h: number; last_run_at?: string | null };
  simulation?: { scenarios: number; runs_24h: number; mode: "simulation" };
}
export type OverviewStateExt = OverviewState & OptionalSections & { memory: (OverviewState["memory"] & { duplicates_open?: number; contradictions_open?: number; embedding_model?: string; neural_embeddings?: boolean }) | null };

export type SectionKey = "tasks" | "conversations" | "memory" | "models" | "security" | "compute" | "budgets" | "usage_24h" | "audit" | "integrations";

/** Only link to pages that exist in Phase 1 (CONTRACT section 10). */
export const SECTION_LINKS: Record<SectionKey, { href: string; label: string }> = {
  tasks: { href: "/task-history", label: "Task history" },
  conversations: { href: "/chat", label: "Open chat" },
  memory: { href: "/knowledge", label: "Knowledge" },
  models: { href: "/models", label: "Models" },
  security: { href: "/security", label: "Security" },
  compute: { href: "/settings", label: "Compute settings" },
  budgets: { href: "/settings", label: "Budgets" },
  usage_24h: { href: "/analytics", label: "Analytics" },
  audit: { href: "/security", label: "Audit log" },
  integrations: { href: "/settings", label: "Integrations" },
};

export function isSectionUnavailable(state: OverviewState, key: SectionKey): boolean {
  return state[key] == null;
}

const MATURITY_ORDER: Maturity[] = ["implemented", "partial", "simulated", "planned", "research"];

export function groupModules(modules: ModuleStatusOut[]): Array<{ maturity: Maturity; items: ModuleStatusOut[] }> {
  return MATURITY_ORDER.map((maturity) => ({ maturity, items: modules.filter((m) => m.maturity === maturity) })).filter((g) => g.items.length > 0);
}

export function formatUptime(seconds: number): string {
  if (!Number.isFinite(seconds) || seconds < 0) return "—";
  const d = Math.floor(seconds / 86400);
  const h = Math.floor((seconds % 86400) / 3600);
  const m = Math.floor((seconds % 3600) / 60);
  if (d > 0) return `${d}d ${h}h`;
  if (h > 0) return `${h}h ${m}m`;
  return `${m}m`;
}

/** Task statuses in display order; unknown statuses from the backend are appended, never dropped. */
export function orderedStatusCounts(counts: Record<string, number>): Array<[string, number]> {
  const known = ["queued", "running", "paused", "interrupted", "succeeded", "failed", "cancelled"];
  const out: Array<[string, number]> = known.filter((k) => k in counts).map((k) => [k, counts[k]!]);
  for (const [k, v] of Object.entries(counts)) if (!known.includes(k)) out.push([k, v]);
  return out;
}
