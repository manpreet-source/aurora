import type { ReliabilityBin } from "./types";
import { pct, plotPoints } from "./util";

const S = 260, P = 34;
const sx = (v: number) => P + v * (S - P - 10);
const sy = (v: number) => S - P - v * (S - P - 10);

/** Reliability diagram. Dashed diagonal = perfect calibration. Points exist only for bins that hold real records. */
export function CalibrationPlot({ bins }: { bins: ReliabilityBin[] }) {
  const pts = plotPoints(bins);
  const max = Math.max(1, ...pts.map((p) => p.count));
  const ticks = [0, 0.25, 0.5, 0.75, 1];
  return (
    <div className="grid gap-4 lg:grid-cols-[auto_1fr]">
      <svg viewBox={`0 0 ${S} ${S}`} role="img" className="mx-auto h-auto w-full max-w-xs"
        aria-label={`Reliability diagram with ${pts.length} populated bins. Exact values are in the table.`}>
        {ticks.map((t) => (
          <g key={t}>
            <line x1={sx(t)} x2={sx(t)} y1={sy(0)} y2={sy(1)} stroke="currentColor" className="text-white/8" />
            <line x1={sx(0)} x2={sx(1)} y1={sy(t)} y2={sy(t)} stroke="currentColor" className="text-white/8" />
            <text x={sx(t)} y={S - P + 14} textAnchor="middle" className="fill-muted" fontSize="9">{t * 100}</text>
            <text x={P - 6} y={sy(t) + 3} textAnchor="end" className="fill-muted" fontSize="9">{t * 100}</text>
          </g>
        ))}
        <line x1={sx(0)} y1={sy(0)} x2={sx(1)} y2={sy(1)} stroke="currentColor" strokeDasharray="4 4" className="text-muted" />
        {pts.length > 1 && (
          <polyline fill="none" stroke="currentColor" strokeWidth="1.5" className="text-accent/60"
            points={[...pts].sort((a, b) => a.x - b.x).map((p) => `${sx(p.x)},${sy(p.y)}`).join(" ")} />
        )}
        {pts.map((p) => (
          <circle key={p.label} cx={sx(p.x)} cy={sy(p.y)} r={3 + 5 * (p.count / max)} className="fill-accent" fillOpacity="0.85" />
        ))}
        <text x={(S + P) / 2} y={S - 4} textAnchor="middle" className="fill-muted" fontSize="9">Mean stated confidence (%)</text>
        <text transform={`translate(9 ${(S - P) / 2}) rotate(-90)`} textAnchor="middle" className="fill-muted" fontSize="9">Observed accuracy (%)</text>
      </svg>
      <div className="min-w-0 overflow-x-auto">
        <table className="w-full text-left text-xs tabular-nums">
          <caption className="sr-only">Reliability bins</caption>
          <thead className="text-muted"><tr><th scope="col" className="py-1 pr-3 font-medium">Confidence bin</th><th scope="col" className="pr-3 font-medium">Records</th><th scope="col" className="pr-3 font-medium">Mean confidence</th><th scope="col" className="font-medium">Accuracy</th></tr></thead>
          <tbody>
            {bins.map((b) => (
              <tr key={`${b.lower}-${b.upper}`} className="border-t border-line">
                <th scope="row" className="py-1 pr-3 font-normal">{pct(b.lower, 0)} to {pct(b.upper, 0)}</th>
                <td className="pr-3">{b.count}</td><td className="pr-3">{pct(b.mean_confidence)}</td><td>{pct(b.accuracy)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
