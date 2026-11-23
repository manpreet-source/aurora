"use client";

import { useState } from "react";
import { Badge, Button, Card, EmptyState, ErrorState, Input, LoadingState, Tabs, useToast } from "@/components/ui";
import { formatRelative } from "@/lib/format";
import { toErrorInfo } from "./api";
import { reviewApi } from "./ext-api";
import type { ContradictionOut, DuplicateGroupOut, PoisonReviewItemOut, RunOut } from "./ext-types";
import { truncate } from "./util";
import { useLoad } from "./use-load";

const select = "h-10 rounded-lg border border-line-strong bg-bg-2 px-3 text-sm text-text";
const RUN_KINDS = ["all", "dedupe", "contradictions", "freshness", "poison_review", "consolidate"];

/** Consolidation, contradiction and poisoning review. Every decision is a human action; nothing is auto-applied. */
export function ReviewPanel({ canManage }: { canManage: boolean }) {
  const [tab, setTab] = useState("contradictions");
  const [version, setVersion] = useState(0);
  const bump = () => setVersion((v) => v + 1);
  return (
    <div className="space-y-4">
      <RunsCard canManage={canManage} onStarted={bump} />
      <Tabs label="Review queues" value={tab} onChange={setTab} items={[
        { id: "contradictions", label: "Contradictions", content: <Contradictions canManage={canManage} version={version} /> },
        { id: "duplicates", label: "Near-duplicates", content: <Duplicates canManage={canManage} version={version} /> },
        { id: "poison", label: "Poisoning review", content: <Poison canManage={canManage} version={version} /> },
      ]} />
    </div>
  );
}

function RunsCard({ canManage, onStarted }: { canManage: boolean; onStarted: () => void }) {
  const { toast } = useToast();
  const [kind, setKind] = useState("all");
  const [dry, setDry] = useState(true);
  const [busy, setBusy] = useState(false);
  const runs = useLoad((s) => reviewApi.runs(s), []);

  async function start() {
    if (!dry && !window.confirm("This run may merge, expire or flag records. Continue with a real (non dry-run) pass?")) return;
    setBusy(true);
    try {
      await reviewApi.startRun(kind, dry);
      toast(dry ? "Dry run queued (report only)" : "Consolidation run queued", "ok");
      runs.reload(); onStarted();
    } catch (e) { toast(toErrorInfo(e).message, "error"); } finally { setBusy(false); }
  }

  const latest: RunOut | undefined = runs.data?.items[0];
  return (
    <Card className="space-y-3">
      <div className="flex flex-wrap items-end gap-3">
        <div>
          <h2 className="text-sm font-semibold">Consolidation runs</h2>
          <p className="text-xs text-muted">Detection is heuristic (hash/embedding similarity, negation and number rules), not semantic proof.</p>
        </div>
        {canManage && (
          <div className="ml-auto flex flex-wrap items-center gap-2">
            <select aria-label="Run kind" className={select} value={kind} onChange={(e) => setKind(e.target.value)}>{RUN_KINDS.map((k) => <option key={k} value={k}>{k.replace("_", " ")}</option>)}</select>
            <label className="flex items-center gap-1.5 text-sm"><input type="checkbox" checked={dry} onChange={(e) => setDry(e.target.checked)} /> Dry run</label>
            <Button variant="primary" loading={busy} onClick={() => void start()}>Start run</Button>
          </div>
        )}
      </div>
      {runs.loading && !runs.data ? <LoadingState label="Loading runs" lines={1} />
        : runs.error ? <p className="text-sm text-danger">Runs could not be loaded: {runs.error.message}{runs.error.requestId ? ` (request id ${runs.error.requestId})` : ""}</p>
        : !latest ? <p className="text-sm text-muted">No consolidation run has been started yet.</p>
        : (
          <div className="text-xs text-muted" aria-live="polite">
            Latest: <Badge tone={latest.state === "succeeded" ? "ok" : latest.state === "failed" ? "danger" : "accent"}>{latest.state}</Badge> {latest.kind} {latest.dry_run ? "(dry run)" : ""} · {formatRelative(latest.created_at)}
            {Object.keys(latest.summary).length > 0 && <> · {Object.entries(latest.summary).map(([k, v]) => `${k} ${String(v)}`).join(", ")}</>}
            {latest.error && <span className="text-danger"> · {latest.error}</span>}
            {(latest.state === "queued" || latest.state === "running") && <> · <button type="button" className="underline" onClick={runs.reload}>Refresh</button></>}
          </div>
        )}
    </Card>
  );
}

function Excerpt({ id }: { id: string }) {
  const r = useLoad((s) => reviewApi.record(id, s), [id]);
  if (r.loading) return <p className="text-xs text-muted">Loading record…</p>;
  if (r.error) return <p className="text-xs text-muted">Record {id.slice(0, 8)} unavailable ({r.error.status === 404 ? "deleted or not visible" : r.error.message}).</p>;
  const rec = r.data!;
  return (
    <div className="rounded-md border border-line p-2 text-xs">
      <p className="whitespace-pre-wrap break-words text-text">{truncate(rec.content, 280)}</p>
      <p className="mt-1 text-muted">{rec.verification.replace("_", " ")} · {rec.status} · source {rec.source.type} · <span className="font-mono">{id.slice(0, 8)}</span></p>
    </div>
  );
}

function Queue<T extends { id: string; created_at: string }>({ title, load, version, render, empty }: {
  title: string;
  load: (status: string, s: AbortSignal) => Promise<{ items: T[] }>;
  version: number;
  render: (item: T, reload: () => void) => React.ReactNode;
  empty: string;
}) {
  const [status, setStatus] = useState("open");
  const q = useLoad((s) => load(status, s), [status, version]);
  return (
    <div className="space-y-3">
      <div className="flex items-center gap-2">
        <select aria-label={`${title} status`} className={select} value={status} onChange={(e) => setStatus(e.target.value)}>
          <option value="open">open / pending</option><option value="closed">resolved / merged / released</option>
        </select>
        <button type="button" className="text-xs text-muted underline" onClick={q.reload}>Refresh</button>
      </div>
      {q.loading && !q.data ? <LoadingState label={`Loading ${title}`} lines={2} />
        : q.error ? <ErrorState title={`Could not load ${title}`} message={q.error.message} requestId={q.error.requestId} onRetry={q.reload} />
        : !q.data || q.data.items.length === 0 ? <EmptyState title={empty} description="Run a consolidation pass to look for new items." />
        : <ul className="space-y-3" aria-label={title}>{q.data.items.map((i) => <li key={i.id} className="space-y-2 rounded-(--radius-card) border border-line bg-surface/60 p-4">{render(i, q.reload)}</li>)}</ul>}
    </div>
  );
}

function useAct(reload: () => void) {
  const { toast } = useToast();
  const [busy, setBusy] = useState(false);
  return { busy, run: async (fn: () => Promise<unknown>, ok: string) => {
    setBusy(true);
    try { await fn(); toast(ok, "ok"); reload(); } catch (e) { toast(toErrorInfo(e).message, "error"); } finally { setBusy(false); }
  } };
}

function Contradictions({ canManage, version }: { canManage: boolean; version: number }) {
  return <Queue<ContradictionOut> title="contradictions" version={version} empty="No contradictions in this queue"
    load={(st, s) => reviewApi.contradictions(st === "open" ? "open" : "resolved", s)}
    render={(c, reload) => <ContradictionItem c={c} canManage={canManage} reload={reload} />} />;
}

function ContradictionItem({ c, canManage, reload }: { c: ContradictionOut; canManage: boolean; reload: () => void }) {
  const [note, setNote] = useState("");
  const [keep, setKeep] = useState("");
  const { busy, run } = useAct(reload);
  const open = c.status === "open";
  return (
    <>
      <div className="flex flex-wrap items-center gap-2"><Badge tone={open ? "warm" : "ok"}>{c.status}</Badge><span className="text-xs text-muted">rule: {c.reason} (heuristic)</span><span className="ml-auto text-xs text-muted">{formatRelative(c.created_at)}</span></div>
      <div className="grid gap-2 sm:grid-cols-2"><Excerpt id={c.record_a} /><Excerpt id={c.record_b} /></div>
      {!open && c.resolution && <p className="text-xs text-muted">Resolution: {c.resolution}</p>}
      {open && canManage && (
        <div className="flex flex-wrap items-end gap-2">
          <Input aria-label="Resolution note" placeholder="Why (required)" className="min-w-48 flex-1" value={note} maxLength={2000} onChange={(e) => setNote(e.target.value)} />
          <select aria-label="Record to keep" className={select} value={keep} onChange={(e) => setKeep(e.target.value)}><option value="">Keep both</option><option value={c.record_a}>Keep first</option><option value={c.record_b}>Keep second</option></select>
          <Button variant="primary" loading={busy} disabled={!note.trim()} onClick={() => void run(() => reviewApi.resolveContradiction(c.id, "resolved", note.trim(), keep || null), "Contradiction resolved")}>Resolve</Button>
          <Button loading={busy} disabled={!note.trim()} onClick={() => void run(() => reviewApi.resolveContradiction(c.id, "dismissed", note.trim(), null), "Contradiction dismissed")}>Dismiss</Button>
        </div>
      )}
    </>
  );
}

function Duplicates({ canManage, version }: { canManage: boolean; version: number }) {
  return <Queue<DuplicateGroupOut> title="duplicate groups" version={version} empty="No near-duplicate groups in this queue"
    load={(st, s) => reviewApi.duplicates(st === "open" ? "open" : "merged", s)}
    render={(g, reload) => <DuplicateItem g={g} canManage={canManage} reload={reload} />} />;
}

function DuplicateItem({ g, canManage, reload }: { g: DuplicateGroupOut; canManage: boolean; reload: () => void }) {
  const [keep, setKeep] = useState(g.record_ids[0] ?? "");
  const { busy, run } = useAct(reload);
  return (
    <>
      <div className="flex flex-wrap items-center gap-2"><Badge tone={g.status === "open" ? "warm" : "ok"}>{g.status}</Badge><Badge>similarity {g.similarity.toFixed(3)}</Badge><span className="text-xs text-muted">method: {g.method}</span></div>
      <fieldset className="space-y-2" disabled={g.status !== "open"}>
        <legend className="sr-only">Record to keep</legend>
        {g.record_ids.map((id) => (
          <label key={id} className="flex items-start gap-2"><input type="radio" name={`keep-${g.id}`} className="mt-2" checked={keep === id} onChange={() => setKeep(id)} /><span className="flex-1"><Excerpt id={id} /></span></label>
        ))}
      </fieldset>
      {g.status === "open" && canManage && (
        <div className="flex gap-2">
          <Button variant="primary" loading={busy} onClick={() => void run(() => reviewApi.decideDuplicate(g.id, "merge", keep), "Merged; provenance links kept")}>Merge into selected</Button>
          <Button loading={busy} onClick={() => void run(() => reviewApi.decideDuplicate(g.id, "dismiss", null), "Dismissed")}>Not duplicates</Button>
        </div>
      )}
    </>
  );
}

function Poison({ canManage, version }: { canManage: boolean; version: number }) {
  return <Queue<PoisonReviewItemOut> title="poisoning review" version={version} empty="Nothing awaiting poisoning review"
    load={(st, s) => reviewApi.poison(st === "open" ? "pending" : "released", s)}
    render={(p, reload) => <PoisonItem p={p} canManage={canManage} reload={reload} />} />;
}

function PoisonItem({ p, canManage, reload }: { p: PoisonReviewItemOut; canManage: boolean; reload: () => void }) {
  const { busy, run } = useAct(reload);
  return (
    <>
      <div className="flex flex-wrap items-center gap-1.5"><Badge tone={p.status === "pending" ? "danger" : "neutral"}>{p.status}</Badge>{p.reasons.map((r) => <Badge key={r} tone="warm">{r}</Badge>)}</div>
      <Excerpt id={p.record_id} />
      {p.status === "pending" && canManage && (
        <div className="flex gap-2">
          <Button loading={busy} onClick={() => void run(() => reviewApi.decidePoison(p.id, "release", null), "Released from quarantine")}>Release</Button>
          <Button variant="danger" loading={busy} onClick={() => { if (window.confirm("Purge this record permanently?")) void run(() => reviewApi.decidePoison(p.id, "purge", null), "Purged"); }}>Purge</Button>
        </div>
      )}
    </>
  );
}
