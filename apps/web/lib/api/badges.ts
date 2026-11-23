/** Honesty badge vocabulary (mirrors backend contracts/nav.py BADGES; the UI must not invent others). */

export type BadgeKey =
  | "simulated"
  | "simulation"
  | "unverified"
  | "unavailable"
  | "not_configured"
  | "experimental"
  | "non_neural"
  | "aurora_generated"
  | "published"
  | "verified"
  | "expert_attested"
  | "approval_required"
  | "unexecuted"
  | "demo_scale";

export type BadgeTone = "neutral" | "info" | "caution" | "danger";

export interface BadgeSpec {
  key: BadgeKey;
  label: string;
  tone: BadgeTone;
  meaning: string;
}

const B = (key: BadgeKey, label: string, tone: BadgeTone, meaning: string): [BadgeKey, BadgeSpec] => [key, { key, label, tone, meaning }];

export const BADGES: Record<BadgeKey, BadgeSpec> = Object.fromEntries([
  B("simulated", "Simulated", "caution", "Produced by a stand-in (deterministic fallback model, simulator, stub). Not real-world or real-model evidence."),
  B("simulation", "Simulation", "caution", "A computed model of a system (physics, quantum, robot). Results describe the model, not reality."),
  B("unverified", "Unverified", "caution", "Implemented but never exercised against the real external system."),
  B("unavailable", "Unavailable", "danger", "Dependency missing or unreachable here (no GPU, docker, hardware, credentials, network)."),
  B("not_configured", "Not configured", "neutral", "Needs credentials or a URL that are not set."),
  B("experimental", "Experimental", "caution", "Research-grade; no production claims."),
  B("non_neural", "Non-neural", "neutral", "Local hashing/lexical method, not a learned neural model."),
  B("aurora_generated", "AURORA-generated", "info", "Produced by an AURORA agent/model; not a published or verified finding."),
  B("published", "Published", "info", "Claimed in a published source; not independently verified by AURORA."),
  B("verified", "Verified", "info", "Independently confirmed with recorded evidence."),
  B("expert_attested", "Expert-attested", "info", "Entered by a human expert; credentials are self-declared and unverified."),
  B("approval_required", "Approval required", "caution", "Needs a bound, single-use human approval."),
  B("unexecuted", "Unexecuted", "caution", "Written but never run in this environment (e.g. Postgres RLS SQL)."),
  B("demo_scale", "Demonstration scale", "neutral", "Real computation on a deliberately small problem."),
]) as Record<BadgeKey, BadgeSpec>;

const has = (o: Record<string, unknown>, k: string): unknown => (o as Record<string, unknown>)[k];

/**
 * Derive the honesty badges that a response object must show from its flag fields
 * (`simulated`, `availability`, `mode`, `neural`, `verification`, `origin`, `requires_approval`, ...).
 * Only flags that are present produce badges; nothing is ever assumed.
 */
export function badgesFor(obj: unknown): BadgeSpec[] {
  if (!obj || typeof obj !== "object") return [];
  const o = obj as Record<string, unknown>;
  const keys = new Set<BadgeKey>();
  if (has(o, "simulated") === true) keys.add("simulated");
  const av = has(o, "availability");
  if (av === "simulation") keys.add("simulation");
  else if (av === "unverified" || av === "not_configured" || av === "unavailable") keys.add(av);
  if (has(o, "mode") === "simulation") keys.add("simulation");
  if (has(o, "neural") === false) keys.add("non_neural");
  const ver = has(o, "verification");
  if (ver === "source_verified" || ver === "verified") keys.add("verified");
  else if (ver === "published") keys.add("published");
  else if (ver === "experimental") keys.add("experimental");
  const origin = has(o, "origin");
  if (origin === "aurora_generated" || origin === "published") keys.add(origin);
  if (has(o, "requires_approval") === true || has(o, "approval_required") === true) keys.add("approval_required");
  if (has(o, "unexecuted") === true) keys.add("unexecuted");
  if (has(o, "demo_scale") === true) keys.add("demo_scale");
  if (has(o, "expert_attested") === true) keys.add("expert_attested");
  return [...keys].map((k) => BADGES[k]);
}

/** Badge for a bare Availability value ("available" yields none). */
export function availabilityBadge(a: string | null | undefined): BadgeSpec | null {
  return a === "simulation" ? BADGES.simulation : a === "unverified" || a === "not_configured" || a === "unavailable" ? BADGES[a] : null;
}
