"use client";
import { useEffect, useMemo, useState } from "react";
import { Badge, Button, Card, CardHeader, EmptyState, ErrorState, Skeleton, Table, TBody, Td, Th, THead, Tr } from "@/components/ui";
import { SimulatedBadge } from "@/components/shell/SimulatedBadge";
import { downloadExport, simApi, toErrorInfo, type ErrorInfo } from "./api";
import { LineChart } from "./charts";
import type { SeriesOut, SimRunOut } from "./types";
import { useLoad } from "./use-load";
import { fmt, stateTone, summaryEntries } from "./util";

const ACTIVE = new Set(["queued", "running"]);

export function ResultsTab({ runId }: { runId: string | null }) {
  const [tick, setTick] = useState(0);
  const run = useLoad<SimRunOut | null>((s) => (runId ? simApi.getRun(runId, s) : Promise.resolve(null)), [runId, tick]);
  const state = run.data?.state;

  // Poll only while a background task is still queued/running; stops as soon as it settles.
  useEffect(() => {
    if (!state || !ACTIVE.has(state)) return;
    const id = setInterval(() => setTick((t) => t + 1), 1500);
    return () => clearInterval(id);
  }, [state]);

  if (!runId) return <EmptyState title="No run selected" description="Run a scenario, or open a run from the History tab, to see its results here." />;
  if (run.error) return <ErrorState title="Could not load run" message={run.error.message} requestId={run.error.requestId} onRetry={run.reload} />;
  if (!run.data) return <Skeleton className="h-64 w-full" />;
  const r = run.data;
  return (
    <div className="space-y-4">
      <Card>
        <CardHeader
          title={<span className="font-mono text-sm">{r.domain}</span>}
          description={`Run ${r.id} · scenario v${r.scenario_version} · seed ${r.seed}${r.duration_ms !== null ? ` · ${fmt(r.duration_ms)} ms` : ""} · ${new Date(r.created_at).toLocaleString()}`}
          actions={<div className="flex gap-2"><Badge tone={stateTone(r.state)}>{r.state}</Badge><SimulatedBadge label={r.mode} /></div>}
        />
        <p className="text-sm text-muted">These numbers are the output of a model under the assumptions below. They are not measurements and not predictions of real events.</p>
        {ACTIVE.has(r.state) && <p role="status" className="mt-3 text-sm text-accent">Run is {r.state}. Results appear when it finishes.</p>}
        {r.error && <p role="alert" className="mt-3 text-sm text-danger">Run error: {r.error}</p>}
        <ExportBar id={r.id} disabled={r.state !== "succeeded"} />
      </Card>
      {r.state === "succeeded" && <Summary run={r} />}
      {r.state === "succeeded" && r.series_keys.length > 0 && <SeriesPanel runId={r.id} />}
      <Card>
        <CardHeader title="Assumptions panel" description="Copied from the scenario when the run started; immutable for this run." />
        <p className="whitespace-pre-wrap text-sm">{r.assumptions}</p>
        <h3 className="mt-4 text-xs font-medium uppercase tracking-wide text-muted">Effective parameters</h3>
        <dl className="mt-2 grid grid-cols-[auto_1fr] gap-x-4 gap-y-1 text-sm">
          {summaryEntries(r.parameters).map(([k, v]) => (<div key={k} className="contents"><dt className="font-mono text-muted">{k}</dt><dd className="font-mono">{fmt(v)}</dd></div>))}
        </dl>
      </Card>
    </div>
  );
}

function ExportBar({ id, disabled }: { id: string; disabled: boolean }) {
  const [busy, setBusy] = useState<string | null>(null);
  const [err, setErr] = useState<ErrorInfo | null>(null);
  async function go(format: "csv" | "json", part: string) {
    setBusy(`${format}:${part}`); setErr(null);
    try { await downloadExport(id, format, part); } catch (e) { setErr(toErrorInfo(e)); } finally { setBusy(null); }
  }
  return (
    <div className="mt-4 flex flex-wrap items-center gap-2" role="group" aria-label="Export run">
      <Button size="sm" onClick={() => void go("json", "auto")} loading={busy === "json:auto"} disabled={disabled || busy !== null}>Export JSON (full record)</Button>
      <Button size="sm" onClick={() => void go("csv", "summary")} loading={busy === "csv:summary"} disabled={disabled || busy !== null}>Export summary CSV</Button>
      <Button size="sm" onClick={() => void go("csv", "series")} loading={busy === "csv:series"} disabled={disabled || busy !== null}>Export series CSV</Button>
      {err && <span role="alert" className="text-xs text-danger">{err.message}{err.requestId ? ` (request id ${err.requestId})` : ""}</span>}
    </div>
  );
}

function Summary({ run }: { run: SimRunOut }) {
  const rows = summaryEntries(run.summary);
  if (!rows.length) return <EmptyState title="This run produced no summary values" />;
  return (
    <Card>
      <CardHeader title="Summary" description="Scalar results computed by the model." />
      <dl className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
        {rows.map(([k, v]) => (
          <div key={k} className="rounded-lg border border-line p-3">
            <dt className="font-mono text-xs text-muted">{k}</dt>
            <dd className="mt-1 break-words font-mono text-sm">{fmt(v)}</dd>
          </div>
        ))}
      </dl>
    </Card>
  );
}

function SeriesPanel({ runId }: { runId: string }) {
  const s = useLoad<SeriesOut>((sig) => simApi.series(runId, sig), [runId]);
  const [xKey, setXKey] = useState<string>("");
  const [ys, setYs] = useState<string[] | null>(null);
  const keys = useMemo(() => Object.keys(s.data?.series ?? {}), [s.data]);

  if (s.error) return <ErrorState title="Could not load series" message={s.error.message} requestId={s.error.requestId} onRetry={s.reload} />;
  if (!s.data) return <Skeleton className="h-72 w-full" />;
  const data = s.data;
  const x = xKey || (keys.includes("t") ? "t" : keys.includes("x") ? "x" : "");
  const yKeys = (ys ?? keys.filter((k) => k !== x).slice(0, 1)).filter((k) => k !== x && keys.includes(k));
  const tables = Object.entries(data.tables);
  return (
    <>
      {keys.length > 0 && (
        <Card>
          <CardHeader title="Time series" description="Plotted from the stored series of this run. Choose the x axis and which series share the y axis." />
          <div className="mb-3 flex flex-wrap items-end gap-x-6 gap-y-3">
            <label className="text-xs font-medium text-muted">X axis
              <select value={x} onChange={(e) => setXKey(e.target.value)} className="mt-1.5 block h-9 rounded-lg border border-line-strong bg-bg-2 px-2 text-sm text-text">
                <option value="">sample index</option>
                {keys.map((k) => <option key={k} value={k}>{k}</option>)}
              </select>
            </label>
            <fieldset className="min-w-0">
              <legend className="text-xs font-medium text-muted">Y series</legend>
              <div className="mt-1.5 flex flex-wrap gap-x-4 gap-y-1">
                {keys.filter((k) => k !== x).map((k) => (
                  <label key={k} className="flex items-center gap-1.5 text-sm">
                    <input type="checkbox" checked={yKeys.includes(k)} className="h-4 w-4 accent-[var(--color-accent)]"
                      onChange={(e) => setYs(e.target.checked ? [...yKeys, k] : yKeys.filter((y) => y !== k))} />
                    <span className="font-mono">{k}</span>
                  </label>
                ))}
              </div>
            </fieldset>
          </div>
          {yKeys.length ? (
            <LineChart title={`Series of run ${runId}`} xLabel={x || "sample index"} xs={x ? data.series[x]! : null} series={yKeys.map((k) => ({ name: k, values: data.series[k]! }))} />
          ) : <p className="text-sm text-muted">Select at least one series to plot.</p>}
          <details className="mt-3 text-sm">
            <summary className="cursor-pointer text-accent">Data table (first 25 samples)</summary>
            <div className="mt-2 overflow-x-auto">
              <Table caption="First 25 samples of each stored series">
                <THead><Tr>{keys.map((k) => <Th key={k}>{k}</Th>)}</Tr></THead>
                <TBody>
                  {Array.from({ length: Math.min(25, Math.max(...keys.map((k) => data.series[k]!.length))) }, (_, i) => (
                    <Tr key={i}>{keys.map((k) => <Td key={k} className="font-mono">{data.series[k]![i] === undefined ? "" : fmt(data.series[k]![i])}</Td>)}</Tr>
                  ))}
                </TBody>
              </Table>
            </div>
          </details>
        </Card>
      )}
      {tables.map(([name, rows]) => <TableCard key={name} name={name} rows={rows} />)}
    </>
  );
}

function TableCard({ name, rows }: { name: string; rows: Record<string, unknown>[] }) {
  const cols = [...new Set(rows.flatMap((r) => Object.keys(r)))];
  const shown = rows.slice(0, 100);
  return (
    <Card>
      <CardHeader title={<span className="font-mono text-sm">{name}</span>} description={`${rows.length} row${rows.length === 1 ? "" : "s"}${rows.length > shown.length ? ` (first ${shown.length} shown; export for all)` : ""}`} />
      {!rows.length ? <p className="text-sm text-muted">Empty table.</p> : (
        <div className="overflow-x-auto">
          <Table caption={`Result table ${name}`}>
            <THead><Tr>{cols.map((c) => <Th key={c}>{c}</Th>)}</Tr></THead>
            <TBody>{shown.map((r, i) => <Tr key={i}>{cols.map((c) => <Td key={c} className="font-mono">{fmt(r[c])}</Td>)}</Tr>)}</TBody>
          </Table>
        </div>
      )}
    </Card>
  );
}
