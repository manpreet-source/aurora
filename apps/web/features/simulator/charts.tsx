import { fmt } from "./util";

/** Colour-blind-safe categorical palette; mid-tones read on light and dark backgrounds. */
export const PALETTE = ["#4c8dff", "#e8833a", "#2fb37a", "#c05bd6", "#d9b13b", "#e5566d", "#3cb8c9", "#8c96a8"];

function niceRange(lo: number, hi: number): [number, number] {
  if (!Number.isFinite(lo) || !Number.isFinite(hi)) return [0, 1];
  if (lo === hi) return [lo - 1, hi + 1];
  const pad = (hi - lo) * 0.04;
  return [lo - pad, hi + pad];
}
const ticks = (lo: number, hi: number, n = 5) => Array.from({ length: n }, (_, i) => lo + ((hi - lo) * i) / (n - 1));

const W = 640;
const H = 300;
const M = { l: 56, r: 12, t: 12, b: 36 };

export interface LineSeries { name: string; values: number[] }

/** Multi-series SVG line chart on one shared y scale. x defaults to the sample index. Non-finite samples break the line. */
export function LineChart({ xs, xLabel, series, title }: { xs: number[] | null; xLabel: string; series: LineSeries[]; title: string }) {
  const n = Math.max(0, ...series.map((s) => s.values.length));
  const xAt = (i: number) => (xs && Number.isFinite(xs[i]!) ? xs[i]! : i);
  const xv = Array.from({ length: n }, (_, i) => xAt(i));
  const all = series.flatMap((s) => s.values).filter(Number.isFinite);
  if (!n || !all.length) return <p className="text-sm text-muted">No finite values to plot.</p>;
  const [x0, x1] = niceRange(Math.min(...xv), Math.max(...xv));
  const [y0, y1] = niceRange(Math.min(...all), Math.max(...all));
  const px = (x: number) => M.l + ((x - x0) / (x1 - x0)) * (W - M.l - M.r);
  const py = (y: number) => H - M.b - ((y - y0) / (y1 - y0)) * (H - M.t - M.b);
  const desc = series.map((s) => {
    const f = s.values.filter(Number.isFinite);
    return `${s.name}: min ${fmt(Math.min(...f))}, max ${fmt(Math.max(...f))}`;
  }).join("; ");
  return (
    <figure className="m-0">
      <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label={`${title}. ${n} samples. ${desc}`} className="h-auto w-full text-muted">
        {ticks(y0, y1).map((t) => (
          <g key={`y${t}`}>
            <line x1={M.l} x2={W - M.r} y1={py(t)} y2={py(t)} stroke="currentColor" strokeOpacity={0.18} />
            <text x={M.l - 6} y={py(t) + 4} textAnchor="end" fontSize="10" fill="currentColor">{fmt(Number(t.toPrecision(3)))}</text>
          </g>
        ))}
        {ticks(x0, x1).map((t) => (
          <text key={`x${t}`} x={px(t)} y={H - M.b + 16} textAnchor="middle" fontSize="10" fill="currentColor">{fmt(Number(t.toPrecision(3)))}</text>
        ))}
        <text x={(M.l + W - M.r) / 2} y={H - 4} textAnchor="middle" fontSize="11" fill="currentColor">{xLabel}</text>
        {series.map((s, si) => {
          let d = "";
          let pen = false;
          s.values.forEach((v, i) => {
            if (!Number.isFinite(v)) { pen = false; return; }
            d += `${pen ? "L" : "M"}${px(xv[i]!).toFixed(1)} ${py(v).toFixed(1)}`;
            pen = true;
          });
          return <path key={s.name} d={d} fill="none" stroke={PALETTE[si % PALETTE.length]} strokeWidth={1.8} strokeLinejoin="round" />;
        })}
      </svg>
      <figcaption className="mt-2 flex flex-wrap gap-x-4 gap-y-1 text-xs text-muted">
        {series.map((s, si) => (
          <span key={s.name} className="inline-flex items-center gap-1.5">
            <span aria-hidden className="inline-block h-0.5 w-4" style={{ background: PALETTE[si % PALETTE.length] }} />
            {s.name}
          </span>
        ))}
      </figcaption>
    </figure>
  );
}

/** Horizontal bars, one per run, for a single comparison key. Missing values are shown as n/a, not zero. */
export function BarChart({ bars, title }: { bars: { label: string; value: number | null }[]; title: string }) {
  const vals = bars.map((b) => b.value).filter((v): v is number => v !== null && Number.isFinite(v));
  if (!vals.length) return <p className="text-sm text-muted">No numeric values for this key.</p>;
  const lo = Math.min(0, ...vals);
  const hi = Math.max(0, ...vals);
  const span = hi - lo || 1;
  const rowH = 26;
  const labelW = 120;
  const h = bars.length * rowH + 8;
  const px = (v: number) => labelW + ((v - lo) / span) * (W - labelW - 70);
  return (
    <svg viewBox={`0 0 ${W} ${h}`} role="img" aria-label={`${title}. ${bars.map((b) => `${b.label}: ${fmt(b.value)}`).join("; ")}`} className="h-auto w-full text-muted">
      <line x1={px(0)} x2={px(0)} y1={0} y2={h} stroke="currentColor" strokeOpacity={0.4} />
      {bars.map((b, i) => {
        const y = 4 + i * rowH;
        const v = b.value;
        const x = v === null ? px(0) : Math.min(px(0), px(v));
        const w = v === null ? 0 : Math.abs(px(v) - px(0));
        return (
          <g key={b.label}>
            <text x={labelW - 8} y={y + 15} textAnchor="end" fontSize="11" fill="currentColor">{b.label}</text>
            {v !== null && <rect x={x} y={y + 3} width={Math.max(w, 1)} height={16} rx={3} fill={PALETTE[i % PALETTE.length]} />}
            <text x={Math.max(px(0), v === null ? px(0) : px(v)) + 6} y={y + 15} fontSize="11" fill="currentColor">{fmt(v)}</text>
          </g>
        );
      })}
    </svg>
  );
}
