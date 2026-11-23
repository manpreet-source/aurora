"use client";
import { useCallback, useEffect, useState } from "react";
import { Badge, Button, Card, EmptyState, LoadingState, useToast } from "@/components/ui";
import { learningApi, toErrorInfo, type ErrorInfo } from "./api";
import { LoadError, Stat } from "./Shared";
import type { LearningReportListItem, LearningReportOut, Period } from "./types";
import { useLoad } from "./use-load";
import { fmtCost, fmtTime, humanize, reasonLabel } from "./util";

const PERIODS: Period[] = ["daily", "weekly", "monthly"];

export function ReportsPanel({ canRun }: { canRun: boolean }) {
  const toast = useToast();
  const [period, setPeriod] = useState<Period | "">("");
  const [items, setItems] = useState<LearningReportListItem[]>([]);
  const [next, setNext] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<ErrorInfo | null>(null);
  const [selected, setSelected] = useState<string | null>(null);
  const [genPeriod, setGenPeriod] = useState<Period>("daily");
  const [generating, setGenerating] = useState(false);

  const load = useCallback(async (cursor: string | null, signal?: AbortSignal) => {
    try {
      const p = await learningApi.reports(period, cursor, signal);
      if (signal?.aborted) return;
      setItems((cur) => (cursor ? [...cur, ...p.items] : p.items));
      setNext(p.next_cursor);
      setError(null);
    } catch (e) {
      if (!signal?.aborted) setError(toErrorInfo(e));
    } finally {
      if (!signal?.aborted) setLoading(false);
    }
  }, [period]);

  useEffect(() => {
    const c = new AbortController();
    setLoading(true);
    void load(null, c.signal);
    return () => c.abort();
  }, [load]);

  async function generate() {
    setGenerating(true);
    try {
      const r = await learningApi.generateReport(genPeriod);
      toast.toast(r.empty ? "Report generated: nothing ran in that period" : "Report generated", "ok");
      setSelected(r.id);
      await load(null);
    } catch (e) {
      const i = toErrorInfo(e);
      toast.toast(`Could not generate report: ${i.message}${i.requestId ? ` (request id ${i.requestId})` : ""}`, "error");
    } finally {
      setGenerating(false);
    }
  }

  return (
    <section aria-labelledby="rep-h" className="space-y-4">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <h2 id="rep-h" className="text-sm font-semibold">Learning reports</h2>
        <div className="flex flex-wrap items-end gap-3">
          <label className="text-xs text-muted">Show
            <select value={period} onChange={(e) => setPeriod(e.target.value as Period | "")} className="ml-1 h-9 rounded-lg border border-line-strong bg-bg-2 px-2 text-sm text-text">
              <option value="">All</option>
              {PERIODS.map((p) => <option key={p} value={p}>{humanize(p)}</option>)}
            </select>
          </label>
          <label className="text-xs text-muted">Generate
            <select value={genPeriod} onChange={(e) => setGenPeriod(e.target.value as Period)} className="ml-1 h-9 rounded-lg border border-line-strong bg-bg-2 px-2 text-sm text-text">
              {PERIODS.map((p) => <option key={p} value={p}>{humanize(p)}</option>)}
            </select>
          </label>
          <Button variant="primary" size="sm" loading={generating} disabled={!canRun} title={canRun ? undefined : "Requires learning:run"} onClick={generate}>Generate report</Button>
        </div>
      </div>
      <p className="text-xs text-muted">Reports are computed from stored job runs, validation records and executed evaluations. A period in which nothing ran is reported as empty, never padded.</p>

      <div className="grid gap-4 lg:grid-cols-[18rem_1fr]">
        <div className="space-y-2">
          {loading && <LoadingState label="Loading reports" />}
          {error && <LoadError error={error} onRetry={() => { setLoading(true); void load(null); }} what="reports" />}
          {!loading && !error && items.length === 0 && <EmptyState title="No reports yet" description="Generate one to see what the learning jobs actually did." />}
          {items.length > 0 && (
            <ul className="space-y-1.5" aria-label="Reports">
              {items.map((r) => (
                <li key={r.id}>
                  <button type="button" aria-pressed={selected === r.id} onClick={() => setSelected(r.id)}
                    className={`w-full rounded-lg border px-3 py-2 text-left text-sm transition-colors ${selected === r.id ? "border-accent/60 bg-accent/10" : "border-line hover:bg-white/5"}`}>
                    <span className="flex items-center gap-2"><span className="font-medium">{humanize(r.period)}</span>{r.empty && <Badge>Empty</Badge>}</span>
                    <span className="block text-xs text-muted">{fmtTime(r.period_start).slice(0, 10)} to {fmtTime(r.period_end).slice(0, 10)}</span>
                  </button>
                </li>
              ))}
            </ul>
          )}
          {next && <Button size="sm" onClick={() => void load(next)}>Load more</Button>}
        </div>
        <div aria-live="polite">
          {selected ? <ReportDetail id={selected} /> : <EmptyState title="Select a report" description="Pick one from the list to see its metrics and sections." />}
        </div>
      </div>
    </section>
  );
}

function ReportDetail({ id }: { id: string }) {
  const { data, error, loading, reload } = useLoad((s) => learningApi.report(id, s), [id]);
  const toast = useToast();
  if (loading) return <LoadingState label="Loading report" lines={5} />;
  if (error) return <LoadError error={error} onRetry={reload} what="report" />;
  if (!data) return null;

  async function download(r: LearningReportOut) {
    try {
      const text = await learningApi.exportMarkdown(r.id);
      const url = URL.createObjectURL(new Blob([text], { type: "text/markdown" }));
      const a = document.createElement("a");
      a.href = url;
      a.download = `learning-${r.period}-${r.period_end.slice(0, 10)}.md`;
      a.click();
      URL.revokeObjectURL(url);
    } catch (e) {
      const i = toErrorInfo(e);
      toast.toast(`Export failed: ${i.message}${i.requestId ? ` (request id ${i.requestId})` : ""}`, "error");
    }
  }

  const m = data.metrics;
  return (
    <Card className="space-y-5">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h3 className="text-base font-semibold">{humanize(data.period)} report</h3>
          <p className="text-xs text-muted">{fmtTime(data.period_start)} to {fmtTime(data.period_end)} · generated {fmtTime(data.created_at)} {data.created_by ? "by a user" : "by a scheduled job"}</p>
        </div>
        <Button size="sm" onClick={() => void download(data)}>Export Markdown</Button>
      </div>
      <p className="text-sm text-text">{data.summary}</p>
      {data.empty && <p className="text-sm text-warm">Nothing ran in this period. All figures below are zero.</p>}
      <dl className="grid grid-cols-2 gap-4 sm:grid-cols-3">
        <Stat label="Jobs run" value={m.jobs_run} />
        <Stat label="Jobs failed" value={m.jobs_failed} />
        <Stat label="Sources processed" value={m.sources_processed} />
        <Stat label="Records created" value={m.records_created} />
        <Stat label="Records rejected" value={m.records_rejected} />
        <Stat label="Evaluations run" value={m.evaluations_run} />
        <Stat label="Cost" value={fmtCost(m.cost_usd)} hint="metered" />
        <Stat label="Tokens" value={m.tokens.toLocaleString("en-US")} />
        <Stat label="Simulated requests" value={m.simulated_requests} hint="not real provider calls" />
      </dl>
      {m.top_reject_reasons.length > 0 && (
        <div>
          <h4 className="mb-2 text-xs font-medium text-muted">Top reject reasons</h4>
          <ul className="space-y-1 text-sm">{m.top_reject_reasons.map((r, i) => { const l = reasonLabel(r); return <li key={i} className="flex justify-between gap-3"><span className="break-words">{l.reason}</span>{l.count !== null && <span className="tabular-nums text-muted">{l.count}</span>}</li>; })}</ul>
        </div>
      )}
      {m.latest_scores.length > 0 && (
        <div>
          <h4 className="mb-2 text-xs font-medium text-muted">Latest evaluation scores (executed runs only)</h4>
          <ul className="space-y-1 text-sm">{m.latest_scores.map((s, i) => <li key={i} className="flex justify-between gap-3"><span>{String(s.suite ?? "suite")}</span><span className="tabular-nums text-muted">{typeof s.score === "number" ? s.score.toFixed(3) : "—"}</span></li>)}</ul>
        </div>
      )}
      {data.sections.map((s, i) => (
        <div key={i}>
          <h4 className="mb-1 text-sm font-medium">{s.title ?? `Section ${i + 1}`}</h4>
          {/* Plain text on purpose: report content is never rendered as HTML. */}
          <p className="whitespace-pre-wrap break-words text-sm text-muted">{s.markdown ?? ""}</p>
        </div>
      ))}
    </Card>
  );
}
