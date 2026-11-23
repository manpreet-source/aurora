"use client";
import { useState } from "react";
import { Badge, Button, Table, TBody, Td, Th, THead, Tr, useToast } from "@/components/ui";
import { SimulatedBadge } from "@/components/shell/SimulatedBadge";
import { formatDateTime } from "@/lib/format";
import { expApi, toErrorInfo } from "./api";
import { Json, KV } from "./shared";
import type { ReproductionCheckOut, RunOut } from "./types";
import { formatValue, numericMetricKeys, shortId, statusTone } from "./util";

export function RunsPanel({ runs }: { runs: RunOut[] }) {
  const ok = runs.filter((r) => r.state === "succeeded");
  const keys = numericMetricKeys(ok.map((r) => r.results));
  return (
    <div className="space-y-4">
      {ok.length >= 2 && keys.length > 0 && (
        <Table caption="Measured metrics across succeeded runs">
          <THead><Tr><Th>Run</Th><Th>Seed</Th>{keys.map((k) => <Th key={k} className="text-right">{k}</Th>)}</Tr></THead>
          <TBody>
            {ok.map((r) => (
              <Tr key={r.id}>
                <Td className="font-mono text-xs">{shortId(r.id)}{r.reproduction_of && <span className="ml-1 text-muted">(repro)</span>}</Td>
                <Td className="tabular-nums">{r.seed}</Td>
                {keys.map((k) => <Td key={k} className="text-right tabular-nums">{formatValue(r.results[k])}</Td>)}
              </Tr>
            ))}
          </TBody>
        </Table>
      )}
      <ul className="space-y-3">
        {runs.map((r) => <RunCard key={r.id} run={r} canCheck />)}
      </ul>
    </div>
  );
}

function RunCard({ run, canCheck }: { run: RunOut; canCheck: boolean }) {
  const [check, setCheck] = useState<ReproductionCheckOut | null>(null);
  const [checkError, setCheckError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const { toast } = useToast();
  const resultEntries = Object.entries(run.results);

  async function doCheck() {
    setBusy(true);
    setCheckError(null);
    try {
      setCheck(await expApi.reproduction(run.id));
    } catch (e) {
      const i = toErrorInfo(e);
      setCheck(null);
      setCheckError(`${i.message}${i.requestId ? ` (request id ${i.requestId})` : ""}`);
      toast("No reproduction comparison available for this run", "info");
    } finally {
      setBusy(false);
    }
  }

  return (
    <li className="rounded-(--radius-card) border border-line bg-surface/40 p-4">
      <div className="flex flex-wrap items-center gap-2">
        <span className="font-mono text-sm">{shortId(run.id)}</span>
        <Badge tone={statusTone(run.state)}>{run.state}</Badge>
        {run.simulated && <SimulatedBadge />}
        {run.reproduction_of && <Badge tone="accent" title={`Reproduction of run ${run.reproduction_of}`}>reproduction of {shortId(run.reproduction_of)}</Badge>}
        <span className="ml-auto text-xs text-muted">seed {run.seed} · started {formatDateTime(run.created_at)}{run.finished_at ? ` · finished ${formatDateTime(run.finished_at)}` : ""}</span>
      </div>
      {run.state === "queued" || run.state === "running" ? (
        <p role="status" className="mt-3 text-sm text-muted">{run.state === "queued" ? "Queued. Waiting for the executor." : "Running. Results appear only when the executor records them."}</p>
      ) : null}
      {run.error && <p role="alert" className="mt-3 rounded-lg border border-danger/30 bg-danger/5 p-3 font-mono text-xs text-danger">{run.error}</p>}
      {resultEntries.length > 0 ? (
        <div className="mt-3">
          <h4 className="text-xs font-medium text-muted">Results{run.simulated ? " (simulated, not measured on real systems)" : " (measured by the executor)"}</h4>
          <dl className="mt-2 grid gap-x-6 gap-y-2 sm:grid-cols-2 lg:grid-cols-3">
            {resultEntries.map(([k, v]) => <KV key={k} name={k}><span className="font-mono tabular-nums">{formatValue(v)}</span></KV>)}
          </dl>
        </div>
      ) : run.state === "succeeded" ? (
        <p className="mt-3 text-sm text-muted">This run recorded no results (a manual executor does not produce any).</p>
      ) : null}
      <details className="mt-3 text-sm">
        <summary className="cursor-pointer text-xs text-muted hover:text-text">Reproducibility info and configuration</summary>
        <div className="mt-3 space-y-3">
          {run.repro ? (
            <dl className="grid gap-3 sm:grid-cols-2">
              <KV name="Seed">{run.repro.seed ?? "not recorded"}</KV>
              <KV name="Python">{run.repro.python}</KV>
              <KV name="Environment hash"><span className="break-all font-mono text-xs">{run.repro.env_hash}</span></KV>
              <KV name="Config hash"><span className="break-all font-mono text-xs">{run.repro.config_hash}</span></KV>
              <KV name="Dataset version"><span className="font-mono text-xs">{run.repro.dataset_version_id ?? "none"}</span></KV>
              <KV name="Code reference"><span className="font-mono text-xs">{run.repro.code_ref ?? "not recorded"}</span></KV>
              <div className="sm:col-span-2">
                <dt className="text-xs text-muted">Pinned packages</dt>
                <dd className="mt-0.5 font-mono text-xs">{Object.keys(run.repro.packages).length ? Object.entries(run.repro.packages).map(([k, v]) => `${k}==${v}`).join("  ") : "none recorded"}</dd>
              </div>
            </dl>
          ) : <p className="text-xs text-muted">No reproducibility record was captured for this run.</p>}
          <Json value={run.config} label={`Effective configuration of run ${shortId(run.id)}`} />
          {run.task_id && <p className="text-xs text-muted">Task <a className="font-mono text-accent hover:underline" href={`/task-history?task=${run.task_id}`}>{shortId(run.task_id)}</a></p>}
        </div>
      </details>
      {run.state === "succeeded" && canCheck && (
        <div className="mt-3">
          <Button size="sm" loading={busy} onClick={() => void doCheck()}>Check reproduction</Button>
          {checkError && <p role="status" className="mt-2 text-xs text-muted">{checkError}</p>}
          {check && (
            <div role="status" className="mt-3 rounded-lg border border-line p-3 text-sm">
              <p className="flex items-center gap-2">
                <Badge tone={check.reproducible ? "ok" : "danger"}>{check.reproducible ? "reproducible" : "not reproducible"}</Badge>
                <span className="text-xs text-muted">vs run {shortId(check.original_run_id === run.id ? check.reproduction_run_id : check.original_run_id)} · tolerance {check.tolerance} · {check.same_env_hash ? "same environment" : "environment differs"}</span>
              </p>
              {Object.keys(check.metric_diffs).length > 0 && (
                <ul className="mt-2 grid gap-1 font-mono text-xs sm:grid-cols-2">
                  {Object.entries(check.metric_diffs).map(([k, v]) => <li key={k}>{k}: {v === null ? "not comparable" : `diff ${formatValue(v)}`}</li>)}
                </ul>
              )}
            </div>
          )}
        </div>
      )}
    </li>
  );
}
