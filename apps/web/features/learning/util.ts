import type { BadgeTone } from "@/components/ui";
import type { Cadence, JobOut, JobStatus, RunStatus } from "./types";

export const WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];

export function qs(params: Record<string, string | number | null | undefined>): string {
  const u = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) if (v !== undefined && v !== null && v !== "") u.set(k, String(v));
  const s = u.toString();
  return s ? `?${s}` : "";
}

export function humanize(v: string): string {
  const s = v.replace(/_/g, " ");
  return s.charAt(0).toUpperCase() + s.slice(1);
}

export function runTone(s: RunStatus | null): BadgeTone {
  if (s === "succeeded") return "ok";
  if (s === "failed") return "danger";
  if (s === "running" || s === "scheduled") return "accent";
  if (s === "skipped_budget" || s === "skipped_stopped") return "warm";
  return "neutral";
}

export function jobTone(s: JobStatus): BadgeTone {
  return s === "active" ? "ok" : s === "paused" ? "warm" : "neutral";
}

/** "2026-01-02 03:04 UTC" or an em dash; never invents a time. */
export function fmtTime(iso: string | null | undefined): string {
  if (!iso) return "—";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "—";
  return `${d.toISOString().slice(0, 16).replace("T", " ")} UTC`;
}

export function fmtCost(v: number | null | undefined): string {
  return v === null || v === undefined ? "—" : `$${v.toFixed(v < 0.01 && v > 0 ? 5 : 4)}`;
}

export function fmtDuration(start: string | null, end: string | null): string {
  if (!start || !end) return "—";
  const ms = new Date(end).getTime() - new Date(start).getTime();
  if (!Number.isFinite(ms) || ms < 0) return "—";
  if (ms < 1000) return `${ms} ms`;
  const s = ms / 1000;
  return s < 120 ? `${s.toFixed(1)} s` : `${Math.round(s / 60)} min`;
}

export function scheduleText(j: Pick<JobOut, "cadence" | "interval_minutes" | "hour_utc" | "weekday" | "day_of_month">): string {
  const hh = `${String(j.hour_utc).padStart(2, "0")}:00 UTC`;
  switch (j.cadence as Cadence) {
    case "manual": return "Manual only";
    case "interval": return j.interval_minutes ? `Every ${j.interval_minutes} min` : "Interval (unset)";
    case "daily": return `Daily at ${hh}`;
    case "weekly": return `${WEEKDAYS[j.weekday ?? 0] ?? "Monday"}s at ${hh}`;
    case "monthly": return `Day ${j.day_of_month ?? 1} monthly at ${hh}`;
  }
}

/** Sum only the costs the backend actually metered; `unknown` counts runs without a cost. */
export function sumCost(runs: { cost_usd: number | null }[]): { total: number; known: number; unknown: number } {
  let total = 0;
  let known = 0;
  for (const r of runs) if (r.cost_usd !== null && r.cost_usd !== undefined) { total += r.cost_usd; known++; }
  return { total, known, unknown: runs.length - known };
}

export function reasonLabel(r: Record<string, unknown>): { reason: string; count: number | null } {
  const reason = String(r.reason ?? r.key ?? r.name ?? "unspecified");
  const c = r.count ?? r.n;
  return { reason, count: typeof c === "number" ? c : null };
}

/** Parse a positive integer from a form field; null when blank or invalid. */
export function intOrNull(s: string): number | null {
  const n = Number(s);
  return s.trim() !== "" && Number.isInteger(n) && n >= 0 ? n : null;
}
