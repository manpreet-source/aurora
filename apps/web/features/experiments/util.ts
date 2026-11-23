import type { BadgeTone } from "@/components/ui";
import type { ExperimentStatus, RunState } from "./types";

export const STATUSES: ExperimentStatus[] = ["draft", "running", "completed", "failed", "cancelled"];
/** Executors named by the contract; a custom plugin key may also be typed. */
export const EXECUTORS = ["manual", "simulation", "benchmark", "training"] as const;

export function statusTone(s: ExperimentStatus | RunState): BadgeTone {
  switch (s) {
    case "completed":
    case "succeeded":
      return "ok";
    case "running":
    case "queued":
      return "accent";
    case "failed":
      return "danger";
    case "cancelled":
      return "warm";
    default:
      return "neutral";
  }
}

export function qs(params: Record<string, string | number | null | undefined>): string {
  const u = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) if (v !== undefined && v !== null && v !== "") u.set(k, String(v));
  const s = u.toString();
  return s ? `?${s}` : "";
}

export function splitList(input: string): string[] {
  return [...new Set(input.split(/[,\n]/).map((t) => t.trim()).filter(Boolean))];
}

export type JsonParse = { ok: true; value: Record<string, unknown> } | { ok: false; error: string };

/** Config must be a JSON object; blank means empty config. */
export function parseConfig(text: string): JsonParse {
  if (!text.trim()) return { ok: true, value: {} };
  try {
    const v: unknown = JSON.parse(text);
    if (v === null || typeof v !== "object" || Array.isArray(v)) return { ok: false, error: "Config must be a JSON object, for example {\"learning_rate\": 0.1}." };
    return { ok: true, value: v as Record<string, unknown> };
  } catch (e) {
    return { ok: false, error: `Invalid JSON: ${e instanceof Error ? e.message : "parse error"}` };
  }
}

/** Render a measured value for display; objects are shown as compact JSON, never invented. */
export function formatValue(v: unknown): string {
  if (v === null || v === undefined) return "—";
  if (typeof v === "number") return Number.isInteger(v) ? String(v) : String(Number(v.toPrecision(6)));
  if (typeof v === "string") return v;
  if (typeof v === "boolean") return v ? "true" : "false";
  return JSON.stringify(v);
}

export function shortId(id: string): string {
  return id.slice(0, 8);
}

export function isLive(s: RunState): boolean {
  return s === "queued" || s === "running";
}

/** Numeric metric keys shared by the given runs (for the comparison table). */
export function numericMetricKeys(results: Record<string, unknown>[]): string[] {
  const keys = new Set<string>();
  for (const r of results) for (const [k, v] of Object.entries(r)) if (typeof v === "number") keys.add(k);
  return [...keys].sort();
}

export function isSha256(s: string): boolean {
  return /^[0-9a-f]{64}$/.test(s);
}
