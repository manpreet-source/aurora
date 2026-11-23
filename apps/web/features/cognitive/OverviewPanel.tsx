"use client";
import { Badge, Button, Card, CardHeader, EmptyState, LoadingState } from "@/components/ui";
import { cognitiveApi } from "./api";
import { CalibrationPlot } from "./CalibrationPlot";
import { LoadError, Stat } from "./Shared";
import { useLoad } from "./use-load";
import { fmtTime, gapLabel, num, pct } from "./util";

export function OverviewPanel() {
  const sa = useLoad((s) => cognitiveApi.selfAssessment(s));
  const cal = useLoad((s) => cognitiveApi.calibration(s));
  const errs = useLoad((s) => cognitiveApi.errors(s));
  return (
    <div className="space-y-6">
      <Card>
        <CardHeader title="Self-assessment" description="Accuracy versus stated confidence per area, computed from stored evaluation and feedback records."
          actions={<Button size="sm" onClick={sa.reload} loading={sa.loading}>Refresh</Button>} />
        {sa.loading && !sa.data && <LoadingState label="Loading self-assessment" />}
        {sa.error && <LoadError error={sa.error} onRetry={sa.reload} what="self-assessment" />}
        {sa.data && (sa.data.empty || sa.data.assessments.length === 0 ? (
          <EmptyState title="No graded evidence yet" description="Run evaluations or collect feedback; this view fills only from real records." />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm tabular-nums">
              <caption className="sr-only">Capability assessments</caption>
              <thead className="text-xs text-muted"><tr>
                <th scope="col" className="py-2 pr-4 font-medium">Area</th><th scope="col" className="pr-4 font-medium">Evidence</th>
                <th scope="col" className="pr-4 font-medium">Accuracy</th><th scope="col" className="pr-4 font-medium">Avg confidence</th>
                <th scope="col" className="pr-4 font-medium">Calibration</th><th scope="col" className="font-medium">Source</th></tr></thead>
              <tbody>
                {sa.data.assessments.map((a) => (
                  <tr key={`${a.source}:${a.area}`} className="border-t border-line">
                    <th scope="row" className="py-2 pr-4 font-medium text-text">{a.area}</th>
                    <td className="pr-4">{a.evidence_count}</td><td className="pr-4">{pct(a.accuracy)}</td><td className="pr-4">{pct(a.avg_confidence)}</td>
                    <td className="pr-4 text-muted">{gapLabel(a.calibration_gap)}</td><td><Badge>{a.source}</Badge></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ))}
        {sa.data && (
          <div className="mt-4 grid gap-4 sm:grid-cols-2">
            <div>
              <h3 className="text-xs font-medium text-muted">Known limits</h3>
              {sa.data.limits.length ? <ul className="mt-1 list-disc space-y-1 pl-4 text-sm text-text">{sa.data.limits.map((l) => <li key={l}>{l}</li>)}</ul> : <p className="mt-1 text-sm text-muted">None reported.</p>}
            </div>
            <div>
              <h3 className="text-xs font-medium text-muted">Data sources</h3>
              <p className="mt-1 text-sm text-text">{sa.data.data_sources.length ? sa.data.data_sources.join(", ") : "None"}</p>
              <p className="mt-1 text-xs text-muted">Generated {fmtTime(sa.data.generated_at)}</p>
            </div>
          </div>
        )}
      </Card>

      <Card>
        <CardHeader title="Calibration" description="Does stated confidence match observed accuracy? Reliability diagram over graded records."
          actions={<Button size="sm" onClick={cal.reload} loading={cal.loading}>Refresh</Button>} />
        {cal.loading && !cal.data && <LoadingState label="Loading calibration" />}
        {cal.error && <LoadError error={cal.error} onRetry={cal.reload} what="calibration" />}
        {cal.data && (
          <div className="space-y-4">
            <dl className="grid grid-cols-2 gap-4 sm:grid-cols-4">
              <Stat label="Graded records" value={cal.data.n} hint={`min ${cal.data.min_samples} for scores`} />
              <Stat label="ECE" value={num(cal.data.ece)} hint="lower is better" />
              <Stat label="Brier score" value={num(cal.data.brier)} hint="lower is better" />
              <Stat label="Sources" value={<span className="text-sm">{Object.entries(cal.data.sources).map(([k, v]) => `${k}: ${v}`).join(", ") || "none"}</span>} />
            </dl>
            <p className="text-xs text-muted">{cal.data.note}</p>
            {cal.data.n === 0 ? <EmptyState title="No graded records with a stated confidence" description="No plot is drawn without data." /> : <CalibrationPlot bins={cal.data.bins} />}
          </div>
        )}
      </Card>

      <Card>
        <CardHeader title="Recognised errors" description="Failures found in real task, tool, agent and evaluation records."
          actions={<Button size="sm" onClick={errs.reload} loading={errs.loading}>Refresh</Button>} />
        {errs.loading && !errs.data && <LoadingState label="Loading errors" />}
        {errs.error && <LoadError error={errs.error} onRetry={errs.reload} what="recognised errors" />}
        {errs.data && (errs.data.length === 0 ? <EmptyState title="No recognised errors" description="Nothing has failed in the recorded history, or no history exists yet." /> : (
          <ul className="divide-y divide-line">
            {errs.data.map((e) => (
              <li key={e.id} className="flex flex-wrap items-start gap-x-3 gap-y-1 py-2 text-sm">
                <Badge tone="warm">{e.category}</Badge><Badge>{e.source}</Badge>
                <span className="min-w-0 flex-1 break-words text-text">{e.description}</span>
                <time dateTime={e.occurred_at} className="text-xs text-muted">{fmtTime(e.occurred_at)}</time>
              </li>
            ))}
          </ul>
        ))}
      </Card>
    </div>
  );
}
