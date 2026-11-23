"use client";
import { useState } from "react";
import { Badge, Button, Card, EmptyState, ErrorState, Input, Skeleton } from "@/components/ui";
import { simApi, toErrorInfo, type ErrorInfo } from "./api";
import type { ScenarioOut, SimDomainOut } from "./types";
import { usePages } from "./use-pages";
import { fmt } from "./util";

export function ScenariosTab({
  domains, canRun, canManage, refreshKey, onRun,
}: {
  domains: SimDomainOut[];
  canRun: boolean;
  canManage: boolean;
  refreshKey: number;
  onRun: (s: ScenarioOut, seed: number, async: boolean) => Promise<void>;
}) {
  const [domain, setDomain] = useState("");
  const [q, setQ] = useState("");
  const [query, setQuery] = useState("");
  const list = usePages<ScenarioOut>((c, s) => simApi.scenarios({ domain, q: query }, c, s), [domain, query, refreshKey]);
  const [seeds, setSeeds] = useState<Record<string, string>>({});
  const [asyncRun, setAsyncRun] = useState(false);
  const [busy, setBusy] = useState<string | null>(null);
  const [confirmDel, setConfirmDel] = useState<string | null>(null);
  const [err, setErr] = useState<ErrorInfo | null>(null);

  async function run(s: ScenarioOut) {
    const seed = Number(seeds[s.id] ?? "0");
    if (!Number.isInteger(seed)) { setErr({ message: "Seed must be a whole number.", requestId: null, status: null }); return; }
    setBusy(s.id); setErr(null);
    try { await onRun(s, seed, asyncRun); } catch (e) { setErr(toErrorInfo(e)); } finally { setBusy(null); }
  }
  async function del(s: ScenarioOut) {
    setBusy(s.id); setErr(null);
    try { await simApi.remove(s.id); setConfirmDel(null); list.reload(); } catch (e) { setErr(toErrorInfo(e)); } finally { setBusy(null); }
  }

  return (
    <div className="space-y-4">
      <form className="flex flex-wrap items-end gap-3" role="search" aria-label="Filter scenarios" onSubmit={(e) => { e.preventDefault(); setQuery(q.trim()); }}>
        <label className="space-y-1.5 text-xs font-medium text-muted">Domain
          <select value={domain} onChange={(e) => setDomain(e.target.value)} className="mt-1.5 block h-10 rounded-lg border border-line-strong bg-bg-2 px-3 text-sm text-text">
            <option value="">All domains</option>
            {domains.map((d) => <option key={d.name} value={d.name}>{d.name}</option>)}
          </select>
        </label>
        <label className="space-y-1.5 text-xs font-medium text-muted">Search
          <Input value={q} onChange={(e) => setQ(e.target.value)} className="mt-1.5 w-56" placeholder="Name contains" />
        </label>
        <Button type="submit">Search</Button>
        <label className="ml-auto flex items-center gap-2 text-sm">
          <input type="checkbox" checked={asyncRun} onChange={(e) => setAsyncRun(e.target.checked)} className="h-4 w-4 accent-[var(--color-accent)]" />
          Run as background task
        </label>
      </form>
      {err && <ErrorState message={err.message} requestId={err.requestId} />}
      {list.error && <ErrorState title="Could not load scenarios" message={list.error.message} requestId={list.error.requestId} onRetry={list.reload} />}
      {list.loading && !list.items.length && !list.error && <Skeleton className="h-28 w-full" />}
      {!list.loading && !list.error && !list.items.length && (
        <EmptyState title="No scenarios yet" description="Build one in the Build tab. Scenarios you save appear here and can be re-run with different seeds." />
      )}
      <ul className="space-y-3">
        {list.items.map((s) => (
          <li key={s.id}>
            <Card>
              <div className="flex flex-wrap items-start justify-between gap-2">
                <div>
                  <h3 className="text-sm font-semibold">{s.name}</h3>
                  <p className="mt-0.5 text-xs text-muted"><span className="font-mono">{s.domain}</span> · v{s.version} · {s.run_count} run{s.run_count === 1 ? "" : "s"}</p>
                </div>
                <Badge tone="warm">simulation</Badge>
              </div>
              {s.description && <p className="mt-2 text-sm text-muted">{s.description}</p>}
              <details className="mt-2 text-sm">
                <summary className="cursor-pointer text-accent">Parameters and assumptions</summary>
                <dl className="mt-2 grid grid-cols-[auto_1fr] gap-x-4 gap-y-1 text-xs">
                  {Object.entries(s.parameters).map(([k, v]) => (<div key={k} className="contents"><dt className="font-mono text-muted">{k}</dt><dd className="font-mono">{fmt(v)}</dd></div>))}
                </dl>
                <p className="mt-3 text-xs uppercase tracking-wide text-muted">Assumptions</p>
                <p className="whitespace-pre-wrap">{s.assumptions}</p>
                <p className="mt-3 text-xs uppercase tracking-wide text-muted">Validation notes</p>
                <p className="whitespace-pre-wrap">{s.validation_notes}</p>
              </details>
              <div className="mt-3 flex flex-wrap items-center gap-3">
                <label className="flex items-center gap-2 text-xs text-muted">Seed
                  <Input value={seeds[s.id] ?? "0"} onChange={(e) => setSeeds((m) => ({ ...m, [s.id]: e.target.value }))} inputMode="numeric" className="h-9 w-24" />
                </label>
                <Button variant="primary" size="sm" onClick={() => void run(s)} loading={busy === s.id} disabled={!canRun || busy !== null}>Run</Button>
                {canManage && (confirmDel === s.id ? (
                  <>
                    <Button variant="danger" size="sm" onClick={() => void del(s)} disabled={busy !== null}>Confirm delete (runs keep their copy)</Button>
                    <Button variant="ghost" size="sm" onClick={() => setConfirmDel(null)}>Cancel</Button>
                  </>
                ) : <Button variant="ghost" size="sm" onClick={() => setConfirmDel(s.id)} disabled={busy !== null}>Delete</Button>)}
              </div>
            </Card>
          </li>
        ))}
      </ul>
      {list.hasMore && <Button onClick={list.more} loading={list.loading}>Load more</Button>}
    </div>
  );
}
