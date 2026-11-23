import { cn } from "@/lib/cn";
import type { UsagePoint } from "@/lib/api/types";
import { formatNumber, formatUsd } from "@/lib/format";
import { niceMax, pointValue, type Metric } from "./model";

const LABEL: Record<Metric, string> = { requests: "Requests", tokens: "Tokens", cost_usd: "Cost" };
const fmt = (m: Metric, v: number) => (m === "cost_usd" ? formatUsd(v) : formatNumber(v));

/** Single-series daily bar chart (inline SVG, one accent colour). Every bar carries a title; a data table is available below the chart. */
export function BarChart({ points, metric }: { points: UsagePoint[]; metric: Metric }) {
  const W = 640, H = 200, L = 48, B = 22, T = 8, R = 8;
  const max = niceMax(Math.max(0, ...points.map((p) => pointValue(p, metric))));
  const pw = (W - L - R) / Math.max(points.length, 1);
  const bw = Math.max(1, pw * 0.7);
  const ticks = [0, 0.5, 1].map((f) => f * max);
  const y = (v: number) => T + (H - T - B) * (1 - v / max);
  const every = Math.ceil(points.length / 6);
  return (
    <figure className="m-0">
      <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label={`${LABEL[metric]} per day, ${points.length} days`} className="h-auto w-full">
        {ticks.map((t) => (
          <g key={t}>
            <line x1={L} x2={W - R} y1={y(t)} y2={y(t)} stroke="currentColor" className="text-white/10" strokeDasharray={t === 0 ? undefined : "3 4"} />
            <text x={L - 6} y={y(t) + 3} textAnchor="end" className="fill-muted text-[10px]">{metric === "cost_usd" ? formatUsd(t) : formatNumber(t)}</text>
          </g>
        ))}
        {points.map((p, i) => {
          const v = pointValue(p, metric);
          const x = L + i * pw + (pw - bw) / 2;
          const h = Math.max(v > 0 ? 1.5 : 0, H - B - y(v));
          return (
            <g key={p.day}>
              <rect x={x} y={H - B - h} width={bw} height={h} rx={1.5} className="fill-accent/80 hover:fill-accent">
                <title>{`${p.day}: ${fmt(metric, v)}`}</title>
              </rect>
              {i % every === 0 && <text x={x + bw / 2} y={H - 6} textAnchor="middle" className="fill-muted text-[10px]">{p.day.slice(5)}</text>}
            </g>
          );
        })}
      </svg>
    </figure>
  );
}

export function Meter({ value, max, className }: { value: number; max: number; className?: string }) {
  const pct = max > 0 ? Math.min(100, (value / max) * 100) : 0;
  return (
    <div className={cn("h-1.5 w-full overflow-hidden rounded-full bg-white/8", className)} aria-hidden>
      <div className="h-full rounded-full bg-accent/80" style={{ width: `${pct}%` }} />
    </div>
  );
}
