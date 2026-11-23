import type { BadgeTone } from "@/components/ui";
import type { DomainParam, Json, SimRunState } from "./types";

export function stateTone(s: SimRunState): BadgeTone {
  return s === "succeeded" ? "ok" : s === "failed" ? "danger" : s === "cancelled" ? "warm" : "accent";
}

export type ParamParse = { ok: true; value: unknown } | { ok: false; error: string };

/** Text form value -> typed parameter, validated against the domain schema (the server re-validates). */
export function parseParam(p: DomainParam, raw: string): ParamParse {
  const t = raw.trim();
  if (p.type === "bool") return { ok: true, value: t === "true" };
  if (p.type === "str") return { ok: true, value: raw };
  if (p.type === "list[float]") {
    const parts = t.split(/[,\s]+/).filter(Boolean).map(Number);
    if (!parts.length || parts.some((n) => !Number.isFinite(n))) return { ok: false, error: "Enter numbers separated by commas." };
    return { ok: true, value: parts };
  }
  if (t === "") return { ok: false, error: "Required." };
  const n = Number(t);
  if (!Number.isFinite(n)) return { ok: false, error: "Enter a number." };
  if (p.type === "int" && !Number.isInteger(n)) return { ok: false, error: "Enter a whole number." };
  if (p.min !== null && n < p.min) return { ok: false, error: `Must be at least ${p.min}.` };
  if (p.max !== null && n > p.max) return { ok: false, error: `Must be at most ${p.max}.` };
  return { ok: true, value: n };
}

export function paramToText(v: unknown): string {
  if (Array.isArray(v)) return v.join(", ");
  return v === null || v === undefined ? "" : String(v);
}

export function fmt(v: unknown): string {
  if (typeof v === "number") return Number.isInteger(v) ? String(v) : Math.abs(v) >= 1e6 || (v !== 0 && Math.abs(v) < 1e-4) ? v.toExponential(4) : v.toPrecision(6).replace(/\.?0+$/, "");
  if (v === null || v === undefined) return "n/a";
  if (typeof v === "object") return JSON.stringify(v);
  return String(v);
}

export function summaryEntries(s: Json): [string, unknown][] {
  return Object.entries(s).sort(([a], [b]) => a.localeCompare(b));
}
