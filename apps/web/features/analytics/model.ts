import type { UsageBucket, UsagePoint } from "@/lib/api/types";

export type Metric = "requests" | "tokens" | "cost_usd";
export const RANGES = [7, 14, 30, 90] as const;
export type RangeDays = (typeof RANGES)[number];

export function rangeSince(days: number, now: number = Date.now()): string {
  return new Date(now - days * 86_400_000).toISOString();
}

export function pointValue(p: UsagePoint, m: Metric): number {
  return p[m];
}

/** Fill days missing from the series with zero so the x axis is continuous (the backend only reports days with data). */
export function fillDays(points: UsagePoint[], days: number, now: number = Date.now()): UsagePoint[] {
  const byDay = new Map(points.map((p) => [p.day.slice(0, 10), p]));
  const out: UsagePoint[] = [];
  for (let i = days - 1; i >= 0; i--) {
    const day = new Date(now - i * 86_400_000).toISOString().slice(0, 10);
    out.push(byDay.get(day) ?? { day, requests: 0, tokens: 0, cost_usd: 0 });
  }
  return out;
}

export function errorRate(b: Pick<UsageBucket, "requests" | "errors">): number | null {
  return b.requests > 0 ? b.errors / b.requests : null;
}

export function totalTokens(b: Pick<UsageBucket, "prompt_tokens" | "completion_tokens">): number {
  return b.prompt_tokens + b.completion_tokens;
}

/** Nice axis maximum (1, 2, 5 x 10^n). */
export function niceMax(v: number): number {
  if (!(v > 0)) return 1;
  const exp = Math.floor(Math.log10(v));
  const base = 10 ** exp;
  const f = v / base;
  return (f <= 1 ? 1 : f <= 2 ? 2 : f <= 5 ? 5 : 10) * base;
}

function csvCell(v: string | number | null): string {
  const s = v == null ? "" : String(v);
  const safe = /^[=+\-@\t\r]/.test(s) ? `'${s}` : s; // neutralise spreadsheet formulas
  return /[",\n]/.test(safe) ? `"${safe.replace(/"/g, '""')}"` : safe;
}

export function bucketsToCsv(buckets: UsageBucket[]): string {
  const head = ["key", "requests", "errors", "prompt_tokens", "completion_tokens", "cost_usd", "avg_latency_ms", "p95_latency_ms"];
  const rows = buckets.map((b) => [b.key, b.requests, b.errors, b.prompt_tokens, b.completion_tokens, b.cost_usd, b.avg_latency_ms, b.p95_latency_ms]);
  return [head, ...rows].map((r) => r.map(csvCell).join(",")).join("\n") + "\n";
}

export function pointsToCsv(points: UsagePoint[]): string {
  return ["day,requests,tokens,cost_usd", ...points.map((p) => [p.day, p.requests, p.tokens, p.cost_usd].join(","))].join("\n") + "\n";
}
