import type { BadgeTone } from "@/components/ui";
import type { RecordKind, RecordStatus, Verification } from "@/lib/api/types";

export const KINDS: RecordKind[] = ["fact", "note", "preference", "episode", "document_chunk"];
export const VERIFICATIONS: Verification[] = ["unverified", "user_verified", "source_verified", "disputed"];
export const STATUSES: RecordStatus[] = ["active", "quarantined", "expired", "deleted"];

export function label(v: string): string {
  return v.replace(/_/g, " ");
}

export function verificationTone(v: Verification): BadgeTone {
  return v === "user_verified" || v === "source_verified" ? "ok" : v === "disputed" ? "danger" : "warm";
}

export function statusTone(s: RecordStatus): BadgeTone {
  return s === "active" ? "ok" : s === "quarantined" ? "danger" : "neutral";
}

/** Parse comma/newline separated tags: trimmed, de-duplicated, empties dropped. */
export function parseTags(input: string): string[] {
  return [...new Set(input.split(/[,\n]/).map((t) => t.trim()).filter(Boolean))];
}

export function truncate(s: string, n: number): string {
  return s.length <= n ? s : `${s.slice(0, n).trimEnd()}…`;
}

export function trustPercent(score: number): string {
  return `${Math.round(Math.min(1, Math.max(0, score)) * 100)}%`;
}

export function qs(params: Record<string, string | number | null | undefined>): string {
  const u = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) if (v !== undefined && v !== null && v !== "") u.set(k, String(v));
  const s = u.toString();
  return s ? `?${s}` : "";
}

/** Tone for an availability label. Anything other than `available` is shown as a caveat. */
export function availabilityTone(a: string): BadgeTone {
  return a === "available" ? "ok" : a === "unavailable" ? "danger" : "warm";
}

/** Count nodes per type, sorted by frequency, for the legend. */
export function typeCounts(items: { type: string }[]): [string, number][] {
  const m = new Map<string, number>();
  for (const i of items) m.set(i.type, (m.get(i.type) ?? 0) + 1);
  return [...m].sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0]));
}
