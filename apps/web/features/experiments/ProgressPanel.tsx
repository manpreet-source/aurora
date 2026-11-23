"use client";
import { Badge, Card, LoadingState } from "@/components/ui";
import { formatNumber, formatRelative } from "@/lib/format";
import { expApi } from "./api";
import { LoadError, Stat } from "./shared";
import type { ExperimentStatus } from "./types";
import { statusTone } from "./util";
import { useLoad } from "./use-load";

/** Dashboard of stored-record counts. Every number comes from GET /experiments/progress. */
export function ProgressPanel({ version, onOpen }: { version: number; onOpen: (id: string) => void }) {
  const { data, error, loading, reload } = useLoad((s) => expApi.progress(s), [version]);
  if (error) return <LoadError error={error} onRetry={reload} title="Progress unavailable" />;
  if (loading && !data) return <Card><LoadingState label="Loading progress" lines={2} /></Card>;
  if (!data) return null;
  const decided = data.reproducible + data.not_yet_reproduced;
  return (
    <section aria-label="Experiment progress">
      <Card className="space-y-5">
        <dl className="grid grid-cols-2 gap-4 sm:grid-cols-4 lg:grid-cols-7">
          <Stat name="Total" value={formatNumber(data.total)} />
          <Stat name="Draft" value={formatNumber(data.draft)} />
          <Stat name="Ongoing" value={formatNumber(data.ongoing)} />
          <Stat name="Completed" value={formatNumber(data.completed)} tone={data.completed ? "ok" : undefined} />
          <Stat name="Failed" value={formatNumber(data.failed)} tone={data.failed ? "danger" : undefined} />
          <Stat name="Reproducible" value={formatNumber(data.reproducible)} tone={data.reproducible ? "ok" : undefined} />
          <Stat name="Not yet reproduced" value={formatNumber(data.not_yet_reproduced)} tone={data.not_yet_reproduced ? "warm" : undefined} />
        </dl>
        {data.total > 0 && (
          <div>
            <div
              role="img"
              aria-label={`Status split of ${data.total} experiments: ${data.draft} draft, ${data.ongoing} ongoing, ${data.completed} completed, ${data.failed} failed`}
              className="flex h-2 overflow-hidden rounded-full bg-white/8"
            >
              {([["draft", data.draft, "bg-muted/50"], ["ongoing", data.ongoing, "bg-accent"], ["completed", data.completed, "bg-ok"], ["failed", data.failed, "bg-danger"]] as const).map(([k, n, c]) =>
                n > 0 ? <div key={k} className={c} style={{ width: `${(n / data.total) * 100}%` }} /> : null,
              )}
            </div>
            {decided === 0 && <p className="mt-2 text-xs text-muted">No experiment has been reproduced yet; reproducibility is only reported from recorded comparisons.</p>}
          </div>
        )}
        <div>
          <h2 className="text-xs font-medium text-muted">Recently updated</h2>
          {data.recent.length === 0 ? (
            <p className="mt-1 text-sm text-muted">Nothing yet. Register an experiment to start.</p>
          ) : (
            <ul className="mt-2 divide-y divide-line">
              {data.recent.map((r) => (
                <li key={r.id} className="flex items-center justify-between gap-3 py-2">
                  <button type="button" onClick={() => onOpen(r.id)} className="min-w-0 truncate text-left text-sm text-accent hover:underline">{r.title}</button>
                  <span className="flex shrink-0 items-center gap-2 text-xs text-muted">
                    <Badge tone={statusTone(r.status as ExperimentStatus)}>{r.status}</Badge>
                    <time dateTime={r.updated_at}>{formatRelative(r.updated_at)}</time>
                  </span>
                </li>
              ))}
            </ul>
          )}
        </div>
      </Card>
    </section>
  );
}
