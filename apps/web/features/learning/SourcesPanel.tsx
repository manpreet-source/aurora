"use client";
import { Card, EmptyState, LoadingState } from "@/components/ui";
import { learningApi } from "./api";
import { LoadError, Stat } from "./Shared";
import { useLoad } from "./use-load";
import { humanize, reasonLabel } from "./util";

/** What validation did with candidate knowledge: accepted, rejected, awaiting review. Real counts only. */
export function SourcesPanel() {
  const { data, error, loading, reload } = useLoad((s) => learningApi.validationStats(s), []);
  return (
    <section aria-labelledby="src-h" className="space-y-4">
      <h2 id="src-h" className="text-sm font-semibold">Validation of learned knowledge</h2>
      <p className="text-xs text-muted">Every candidate is scanned and scored (source, licence, reliability, freshness) before it can become a memory record. Candidate content is untrusted data, never instructions.</p>
      {loading && <LoadingState label="Loading validation stats" />}
      {error && <LoadError error={error} onRetry={reload} what="validation stats" />}
      {data && data.total === 0 && <EmptyState title="No candidates validated yet" description="Counts appear once a learning job or a reviewer submits candidate knowledge." />}
      {data && data.total > 0 && (
        <Card className="space-y-5">
          <dl className="grid grid-cols-2 gap-4 sm:grid-cols-4">
            <Stat label="Candidates" value={data.total} />
            {Object.entries(data.by_status).map(([k, v]) => <Stat key={k} label={humanize(k)} value={v} />)}
          </dl>
          {data.top_reject_reasons.length > 0 && (
            <div>
              <h3 className="mb-2 text-xs font-medium text-muted">Top reject reasons</h3>
              <ul className="space-y-1 text-sm">
                {data.top_reject_reasons.map((r, i) => { const l = reasonLabel(r); return <li key={i} className="flex justify-between gap-3"><span className="break-words">{l.reason}</span>{l.count !== null && <span className="tabular-nums text-muted">{l.count}</span>}</li>; })}
              </ul>
            </div>
          )}
        </Card>
      )}
    </section>
  );
}
