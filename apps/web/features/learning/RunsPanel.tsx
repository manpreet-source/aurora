"use client";
import { useCallback, useEffect, useState } from "react";
import { Badge, Button, EmptyState, LoadingState, Table, TBody, Td, Th, THead, Tr } from "@/components/ui";
import { learningApi, toErrorInfo, type ErrorInfo } from "./api";
import { LoadError, Stat } from "./Shared";
import type { JobRunOut, RunStatus } from "./types";
import { fmtCost, fmtDuration, fmtTime, humanize, runTone, sumCost } from "./util";

const FILTERS: (RunStatus | "")[] = ["", "scheduled", "running", "succeeded", "failed", "skipped_budget", "skipped_stopped", "cancelled"];

export function RunsPanel() {
  const [status, setStatus] = useState<RunStatus | "">("");
  const [items, setItems] = useState<JobRunOut[]>([]);
  const [next, setNext] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [more, setMore] = useState(false);
  const [error, setError] = useState<ErrorInfo | null>(null);
  const [open, setOpen] = useState<string | null>(null);

  const load = useCallback(async (cursor: string | null, signal?: AbortSignal) => {
    try {
      const p = await learningApi.runs(status, cursor, signal);
      if (signal?.aborted) return;
      setItems((cur) => (cursor ? [...cur, ...p.items] : p.items));
      setNext(p.next_cursor);
      setError(null);
    } catch (e) {
      if (!signal?.aborted) setError(toErrorInfo(e));
    } finally {
      if (!signal?.aborted) { setLoading(false); setMore(false); }
    }
  }, [status]);

  useEffect(() => {
    const c = new AbortController();
    setLoading(true);
    void load(null, c.signal);
    return () => c.abort();
  }, [load]);

  const cost = sumCost(items);
  const failed = items.filter((r) => r.status === "failed").length;

  return (
    <section aria-labelledby="runs-h" className="space-y-4">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <h2 id="runs-h" className="text-sm font-semibold">Run history</h2>
        <label className="text-xs text-muted">
          Status{" "}
          <select value={status} onChange={(e) => setStatus(e.target.value as RunStatus | "")} className="ml-1 h-9 rounded-lg border border-line-strong bg-bg-2 px-2 text-sm text-text">
            {FILTERS.map((f) => <option key={f} value={f}>{f ? humanize(f) : "All"}</option>)}
          </select>
        </label>
      </div>
      {!loading && !error && items.length > 0 && (
        <dl className="grid grid-cols-2 gap-4 rounded-(--radius-card) border border-line bg-surface/40 p-4 sm:grid-cols-4">
          <Stat label="Runs loaded" value={items.length} hint={next ? "more available" : "all shown"} />
          <Stat label="Failed" value={failed} />
          <Stat label="Metered cost" value={cost.known ? fmtCost(cost.total) : "—"} hint={`${cost.known} of ${items.length} runs reported a cost`} />
          <Stat label="Cost unknown" value={cost.unknown} hint="shown as — in the table" />
        </dl>
      )}
      {loading && <LoadingState label="Loading runs" />}
      {error && <LoadError error={error} onRetry={() => { setLoading(true); void load(null); }} what="runs" />}
      {!loading && !error && items.length === 0 && (
        <EmptyState title={status ? "No runs with this status" : "No runs yet"} description={status ? "Try another status filter." : "No job has executed. Create a job and use Run now, or wait for its schedule."} />
      )}
      {items.length > 0 && (
        <Table caption="Learning job runs">
          <THead><tr><Th>Job</Th><Th>Status</Th><Th>Scheduled</Th><Th>Duration</Th><Th>Cost</Th><Th>Attempt</Th></tr></THead>
          <TBody>
            {items.map((r) => (
              <Tr key={r.id}>
                <Td>
                  <p className="font-medium">{r.job_name}</p>
                  {(r.error || r.result) && (
                    <button type="button" aria-expanded={open === r.id} onClick={() => setOpen(open === r.id ? null : r.id)} className="mt-1 rounded text-xs text-accent underline-offset-2 hover:underline">
                      {open === r.id ? "Hide details" : "Show details"}
                    </button>
                  )}
                  {open === r.id && (
                    <div className="mt-2 space-y-1">
                      {r.error && <p className="break-words text-xs text-danger">{r.error}</p>}
                      {r.result && <pre className="max-h-40 max-w-md overflow-auto rounded-md border border-line bg-bg p-2 font-mono text-xs">{JSON.stringify(r.result, null, 2)}</pre>}
                      {r.task_id && <p className="font-mono text-[11px] text-muted">task {r.task_id}</p>}
                    </div>
                  )}
                </Td>
                <Td><Badge tone={runTone(r.status)}>{humanize(r.status)}</Badge></Td>
                <Td className="whitespace-nowrap text-muted">{fmtTime(r.scheduled_for)}</Td>
                <Td className="whitespace-nowrap tabular-nums text-muted">{fmtDuration(r.started_at, r.finished_at)}</Td>
                <Td className="tabular-nums text-muted">{fmtCost(r.cost_usd)}</Td>
                <Td className="tabular-nums text-muted">{r.attempt}</Td>
              </Tr>
            ))}
          </TBody>
        </Table>
      )}
      {next && <Button loading={more} onClick={() => { setMore(true); void load(next); }}>Load more</Button>}
    </section>
  );
}
