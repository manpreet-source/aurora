import type { BadgeTone } from "@/components/ui";
import type { AdvanceIn, ArtifactKind, IdeaOut, IdeaStage, RunStatus } from "./api";

export const BOARD_STAGES: readonly IdeaStage[] = [
  "idea", "feasibility", "research", "design", "prototype", "testing", "evaluation", "human_review", "approved_release",
];
export const CLOSED_STAGES: readonly IdeaStage[] = ["rejected", "archived"];

export const STAGE: Record<IdeaStage, { label: string; note: string; tone: BadgeTone }> = {
  idea: { label: "Idea", note: "Captured; nothing assessed yet.", tone: "neutral" },
  feasibility: { label: "Feasibility", note: "Checking whether it can be done at all.", tone: "neutral" },
  research: { label: "Research", note: "Gathering evidence.", tone: "neutral" },
  design: { label: "Design", note: "Shaping an approach.", tone: "accent" },
  prototype: { label: "Prototype", note: "Code artifacts exist; run only in the sandbox.", tone: "accent" },
  testing: { label: "Testing", note: "Sandbox test runs.", tone: "accent" },
  evaluation: { label: "Evaluation", note: "Recorded criteria and scores.", tone: "accent" },
  human_review: { label: "Human review", note: "Waiting for a person other than the creator.", tone: "warm" },
  approved_release: { label: "Approved record", note: "A person approved a release record. Nothing is deployed.", tone: "ok" },
  rejected: { label: "Rejected", note: "Closed by a reviewer or gate.", tone: "danger" },
  archived: { label: "Archived", note: "Closed without a decision.", tone: "neutral" },
};

export const RUN_STATUS: Record<RunStatus, { label: string; tone: BadgeTone }> = {
  queued: { label: "Queued", tone: "neutral" },
  running: { label: "Running", tone: "accent" },
  succeeded: { label: "Succeeded", tone: "ok" },
  failed: { label: "Failed", tone: "danger" },
  timeout: { label: "Timed out", tone: "danger" },
  refused: { label: "Refused", tone: "warm" },
  error: { label: "Sandbox error", tone: "danger" },
};

export const GUARANTEE_LABELS: ReadonlyArray<[keyof import("./api").GuaranteeReport, string]> = [
  ["scrubbed_env", "Scrubbed environment"],
  ["temp_workspace", "Temporary workspace"],
  ["cpu_time_limit", "CPU time limit"],
  ["memory_limit", "Memory limit"],
  ["wall_timeout", "Wall-clock timeout"],
  ["network_disabled", "Network disabled"],
  ["filesystem_isolated", "Filesystem isolated"],
  ["process_isolated", "Process isolated"],
];

export const has = (perms: string[] | null, p: string): boolean => !!perms && (perms.includes("*") || perms.includes(p));

/** Stages a person may request from the advance control. The server enforces gates; the release approval is review-only. */
export function advanceTargets(stage: IdeaStage): IdeaStage[] {
  if (stage === "approved_release" || stage === "rejected" || stage === "archived") return [];
  const i = BOARD_STAGES.indexOf(stage);
  const out: IdeaStage[] = [];
  for (const s of BOARD_STAGES.slice(i + 1)) if (s !== "approved_release") out.push(s);
  return [...out, "rejected", "archived"];
}

export function groupByStage(ideas: IdeaOut[]): Record<IdeaStage, IdeaOut[]> {
  const g = Object.fromEntries([...BOARD_STAGES, ...CLOSED_STAGES].map((s) => [s, [] as IdeaOut[]])) as Record<IdeaStage, IdeaOut[]>;
  for (const i of ideas) g[i.stage]?.push(i);
  return g;
}

/** Parse the optional evaluation JSON: must be a JSON object. */
export function parseEvaluation(text: string): { value: Record<string, unknown> | null; error: string | null } {
  const t = text.trim();
  if (!t) return { value: null, error: null };
  try {
    const v: unknown = JSON.parse(t);
    if (typeof v !== "object" || v === null || Array.isArray(v)) return { value: null, error: "Evaluation must be a JSON object, for example {\"criteria\": {\"clarity\": 4}}." };
    return { value: v as Record<string, unknown>, error: null };
  } catch {
    return { value: null, error: "Evaluation is not valid JSON." };
  }
}

export function advanceBody(to: IdeaStage, notes: string, evaluationText: string): { body: AdvanceIn | null; error: string | null } {
  const ev = to === "evaluation" ? parseEvaluation(evaluationText) : { value: null, error: null };
  if (ev.error) return { body: null, error: ev.error };
  return { body: { to_stage: to, notes: notes.trim(), ...(ev.value ? { evaluation: ev.value } : {}) }, error: null };
}

/** Why the current person cannot approve/reject, or null if they can attempt it. */
export function reviewBlocker(idea: IdeaOut, perms: string[] | null, userId: string | null): string | null {
  if (idea.stage !== "human_review") return "Only ideas in Human review can be decided.";
  if (!has(perms, "innovation:approve")) return "Your role does not include innovation:approve.";
  if (userId && idea.created_by === userId) return "You created this idea. A different person must review it.";
  return null;
}

export const CODE_KINDS: readonly ArtifactKind[] = ["code"];
export const TEST_KINDS: readonly ArtifactKind[] = ["tests"];

export function formatBytes(n: number): string {
  if (n < 1024) return `${n} B`;
  if (n < 1024 * 1024) return `${(n / 1024).toFixed(1)} KB`;
  return `${(n / 1024 / 1024).toFixed(1)} MB`;
}

export const shortId = (id: string): string => id.slice(0, 8);
