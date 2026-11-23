"use client";

import { useState } from "react";
import { api } from "@/lib/api";
import { useAction, useCursorQuery } from "@/lib/hooks";
import { useCan } from "@/components/session";
import { Badge, btn, btnPrimary, Card, Denied, Empty, ErrorNote, fmtDate, inputCls, Loading, PageHeader } from "@/components/ui";
import type { AuditEventOut, AuditVerifyOut } from "@aurora/api";

interface Filters { action: string; resource_type: string; outcome: string; since: string; until: string }
const EMPTY: Filters = { action: "", resource_type: "", outcome: "", since: "", until: "" };
const tone = (o: string) => (o === "success" ? "ok" : o === "denied" ? "warn" : "bad");
const iso = (v: string) => (v ? new Date(v).toISOString() : undefined);

export function AuditView() {
  const can = useCan("audit:read");
  const [draft, setDraft] = useState<Filters>(EMPTY);
  const [f, setF] = useState<Filters>(EMPTY);
  const list = useCursorQuery(
    (cursor, s) =>
      api.audit.events(
        { limit: 50, cursor, action: f.action || undefined, resource_type: f.resource_type || undefined, outcome: f.outcome || undefined, since: iso(f.since), until: iso(f.until) },
        s,
      ),
    [f],
    can,
  );
  const [verify, setVerify] = useState<AuditVerifyOut | null>(null);
  const act = useAction();

  if (!can) return <><PageHeader title="Audit log" intro="Tamper-evident record of security-relevant events." /><Denied need="audit:read" /></>;

  const set = (k: keyof Filters) => (e: { target: { value: string } }) => setDraft((d) => ({ ...d, [k]: e.target.value }));
  const exportJson = () => {
    const url = URL.createObjectURL(new Blob([JSON.stringify(list.items, null, 2)], { type: "application/json" }));
    const a = document.createElement("a");
    a.href = url;
    a.download = `audit-events-${new Date().toISOString().slice(0, 19).replace(/[:T]/g, "-")}.json`;
    a.click();
    URL.revokeObjectURL(url);
  };

  return (
    <>
      <PageHeader title="Audit log" intro="Append-only events chained by hash. Verify recomputes the whole chain for your tenant on the server." />
      <div className="space-y-6">
        <Card title="Chain verification" actions={<button type="button" className={btnPrimary} disabled={act.busy} onClick={async () => { await act.run(async () => setVerify(await api.audit.verify())); }}>{act.busy ? "Verifying…" : "Verify chain"}</button>}>
          <ErrorNote message={act.error} />
          {!verify && !act.error ? <p className="text-sm text-muted">Not verified in this view yet. Run verification to check every event against its hash and predecessor.</p> : null}
          {verify ? (
            <div role="status" className="space-y-1 text-sm">
              <p>{verify.valid ? <Badge tone="ok">Chain intact</Badge> : <Badge tone="bad">Chain broken</Badge>} <span className="ml-2">{verify.checked} event{verify.checked === 1 ? "" : "s"} checked</span></p>
              {!verify.valid ? <p className="text-danger">First broken sequence number: {verify.first_broken_seq ?? "unknown"}. Treat the log after that point as untrustworthy and investigate.</p> : null}
              <p className="break-all text-xs text-muted">Head hash: <span className="font-mono">{verify.head_hash || "(empty chain)"}</span></p>
            </div>
          ) : null}
        </Card>

        <Card title="Events" actions={<button type="button" className={btn} onClick={exportJson} disabled={list.items.length === 0}>Export loaded as JSON</button>}>
          <form
            className="mb-4 grid gap-2 sm:grid-cols-2 lg:grid-cols-5"
            onSubmit={(e) => { e.preventDefault(); setF(draft); }}
          >
            <label className="text-xs text-muted">Action<input value={draft.action} onChange={set("action")} placeholder="e.g. user.create" className={`${inputCls} mt-1`} /></label>
            <label className="text-xs text-muted">Resource type<input value={draft.resource_type} onChange={set("resource_type")} placeholder="e.g. user" className={`${inputCls} mt-1`} /></label>
            <label className="text-xs text-muted">Outcome
              <select value={draft.outcome} onChange={set("outcome")} className={`${inputCls} mt-1`}>
                <option value="">Any</option><option value="success">success</option><option value="failure">failure</option><option value="denied">denied</option>
              </select>
            </label>
            <label className="text-xs text-muted">Since<input type="datetime-local" value={draft.since} onChange={set("since")} className={`${inputCls} mt-1`} /></label>
            <label className="text-xs text-muted">Until<input type="datetime-local" value={draft.until} onChange={set("until")} className={`${inputCls} mt-1`} /></label>
            <div className="flex gap-2 sm:col-span-2 lg:col-span-5">
              <button type="submit" className={btnPrimary}>Apply filters</button>
              <button type="button" className={btn} onClick={() => { setDraft(EMPTY); setF(EMPTY); }}>Reset</button>
            </div>
          </form>
          <ErrorNote message={list.error} onRetry={list.reload} />
          {list.loading ? <Loading label="Loading events" /> : null}
          {!list.loading && !list.error && list.items.length === 0 ? <Empty title="No audit events match">Adjust or reset the filters.</Empty> : null}
          {list.items.length > 0 ? (
            <div className="relative overflow-x-auto">
              <table className="w-full min-w-[44rem] text-left text-sm">
                <caption className="sr-only">Audit events, newest first</caption>
                <thead className="text-xs uppercase tracking-wide text-muted">
                  <tr><th scope="col" className="py-2 pr-3">Seq</th><th scope="col" className="py-2 pr-3">Time</th><th scope="col" className="py-2 pr-3">Action</th><th scope="col" className="py-2 pr-3">Resource</th><th scope="col" className="py-2 pr-3">Outcome</th><th scope="col" className="py-2">Detail</th></tr>
                </thead>
                <tbody>
                  {list.items.map((e) => <Row key={e.id} e={e} />)}
                </tbody>
              </table>
            </div>
          ) : null}
          {list.hasMore ? <button type="button" className={`${btn} mt-4`} onClick={list.loadMore} disabled={list.loadingMore}>{list.loadingMore ? "Loading…" : "Load older events"}</button> : null}
        </Card>
      </div>
    </>
  );
}

function Row({ e }: { e: AuditEventOut }) {
  const [open, setOpen] = useState(false);
  return (
    <>
      <tr className="border-t border-line align-top">
        <td className="py-2 pr-3 font-mono text-xs">{e.seq}</td>
        <td className="py-2 pr-3 whitespace-nowrap text-muted">{fmtDate(e.ts)}</td>
        <td className="py-2 pr-3 font-mono text-xs">{e.action}</td>
        <td className="py-2 pr-3 text-xs">{e.resource_type ?? "-"}{e.resource_id ? <span className="block break-all text-muted">{e.resource_id}</span> : null}</td>
        <td className="py-2 pr-3"><Badge tone={tone(e.outcome)}>{e.outcome}</Badge></td>
        <td className="py-2"><button type="button" className="text-xs text-info underline-offset-4 hover:underline" aria-expanded={open} onClick={() => setOpen(!open)}>{open ? "Hide" : "Show"}<span className="sr-only"> details for event {e.seq}</span></button></td>
      </tr>
      {open ? (
        <tr className="bg-bg-2/60">
          <td colSpan={6} className="px-3 py-3">
            <dl className="grid gap-2 text-xs sm:grid-cols-2">
              <div><dt className="text-muted">Actor</dt><dd className="break-all font-mono">{e.actor_id ?? "system"}</dd></div>
              <div><dt className="text-muted">Request id</dt><dd className="break-all font-mono">{e.request_id ?? "-"}</dd></div>
              <div><dt className="text-muted">Previous hash</dt><dd className="break-all font-mono">{e.prev_hash}</dd></div>
              <div><dt className="text-muted">Hash</dt><dd className="break-all font-mono">{e.hash}</dd></div>
            </dl>
            <pre className="mt-2 max-h-48 overflow-auto rounded bg-bg p-2 font-mono text-xs">{JSON.stringify(e.details, null, 2)}</pre>
          </td>
        </tr>
      ) : null}
    </>
  );
}
