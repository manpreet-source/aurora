import type { ReliabilityBin } from "./types";

export const pct = (v: number | null | undefined, digits = 1): string => (v == null ? "n/a" : `${(v * 100).toFixed(digits)}%`);
export const num = (v: number | null | undefined, digits = 3): string => (v == null ? "n/a" : v.toFixed(digits));

export function fmtTime(iso: string | null | undefined): string {
  if (!iso) return "n/a";
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? iso : d.toLocaleString();
}

export interface PlotPoint { x: number; y: number; count: number; label: string }

/** Only bins with real measurements become points; empty bins are never interpolated. */
export function plotPoints(bins: ReliabilityBin[]): PlotPoint[] {
  return bins
    .filter((b) => b.count > 0 && b.mean_confidence != null && b.accuracy != null)
    .map((b) => ({ x: b.mean_confidence as number, y: b.accuracy as number, count: b.count, label: `${pct(b.lower, 0)} to ${pct(b.upper, 0)}` }));
}

/** Positive gap = overconfident (confidence above accuracy). */
export function gapLabel(gap: number | null): string {
  if (gap == null) return "no gap computed";
  if (Math.abs(gap) < 0.02) return "well matched";
  return gap > 0 ? `overconfident by ${pct(gap)}` : `underconfident by ${pct(-gap)}`;
}

export function uncertaintyBand(u: number): "low" | "moderate" | "high" {
  return u < 0.34 ? "low" : u < 0.67 ? "moderate" : "high";
}

/** Split a textarea into non-empty trimmed entries. */
export function splitLines(s: string): string[] {
  return s.split("\n").map((l) => l.trim()).filter(Boolean);
}

export const UUID_RE = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
