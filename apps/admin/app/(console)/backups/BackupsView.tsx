"use client";

import { useState, type FormEvent } from "react";
import { extra, type BackupOut, type BackupVerifyOut, type RestoreOut } from "@/lib/api";
import { useAction, useCursorQuery, useQuery } from "@/lib/hooks";
import { useCan } from "@/components/session";
import { Badge, btn, btnDanger, btnPrimary, Card, Denied, Empty, ErrorNote, Field, fmtBytes, fmtDate, inputCls, Loading, Modal, PageHeader } from "@/components/ui";

const statusTone = (s: string) => (s === "verified" || s === "completed" ? "ok" : s === "failed" ? "bad" : "neutral");

export function BackupsView() {
  const can = useCan("backups:read");
  const canCreate = useCan("backups:create");
  const canManage = useCan("backups:manage");
  const canRestore = useCan("backups:restore");
  const list = useCursorQuery((cursor, s) => extra.backups.list({ limit: 25, cursor }, s), [], can);
  const [creating, setCreating] = useState(false);
  const [deleting, setDeleting] = useState<BackupOut | null>(null);
  const [report, setReport] = useState<{ kind: "verify"; v: BackupVerifyOut } | { kind: "restore"; v: RestoreOut } | null>(null);
  const act = useAction();

  if (!can) return <><PageHeader title="Backups" intro="Database backups." /><Denied need="backups:read" /></>;

  async function doVerify(b: BackupOut) {
    await act.run(async () => { setReport({ kind: "verify", v: await extra.backups.verify(b.id) }); list.reload(); });
  }
  async function doRestore(b: BackupOut) {
    await act.run(async () => { setReport({ kind: "restore", v: await extra.backups.restore(b.id) }); });
  }

  return (
    <>
      <PageHeader
        title="Backups"
        intro="SQLite online backups, encrypted by default. Verify restores into a scratch database and compares row counts. Restore here always targets a scratch file and never touches the live database."
        actions={canCreate ? <button type="button" className={btnPrimary} onClick={() => setCreating(true)}>Create backup</button> : null}
      />
      <div className="space-y-6">
        <ErrorNote message={act.error} />
        {report ? <Report r={report} onClose={() => setReport(null)} /> : null}
        <Card title="Backups">
          <ErrorNote message={list.error} onRetry={list.reload} />
          {list.loading ? <Loading label="Loading backups" /> : null}
          {!list.loading && !list.error && list.items.length === 0 ? <Empty title="No backups yet">Create the first backup to be able to recover this tenant's database.</Empty> : null}
          {list.items.length > 0 ? (
            <div className="relative overflow-x-auto">
              <table className="w-full min-w-[46rem] text-left text-sm">
                <caption className="sr-only">Backups, newest first</caption>
                <thead className="text-xs uppercase tracking-wide text-muted"><tr><th scope="col" className="py-2 pr-3">Backup</th><th scope="col" className="py-2 pr-3">Status</th><th scope="col" className="py-2 pr-3">Size</th><th scope="col" className="py-2 pr-3">Created</th><th scope="col" className="py-2"><span className="sr-only">Actions</span></th></tr></thead>
                <tbody>
                  {list.items.map((b) => (
                    <tr key={b.id} className="border-t border-line align-top">
                      <td className="py-3 pr-3">
                        <div className="font-medium">{b.label || "Untitled backup"}</div>
                        <div className="flex flex-wrap gap-1 pt-1"><Badge>{b.kind}</Badge>{b.encrypted ? <Badge tone="info">encrypted</Badge> : <Badge tone="warn">not encrypted</Badge>}{b.availability !== "available" ? <Badge tone="warn">{b.availability.replace("_", " ")}</Badge> : null}</div>
                        {b.error ? <p className="mt-1 text-xs text-danger">{b.error}</p> : null}
                        {b.sha256 ? <p className="mt-1 break-all font-mono text-[11px] text-muted">sha256 {b.sha256}</p> : null}
                      </td>
                      <td className="py-3 pr-3"><Badge tone={statusTone(b.status)}>{b.status}</Badge>{b.verified_at ? <span className="block text-xs text-muted">{fmtDate(b.verified_at)}</span> : null}</td>
                      <td className="py-3 pr-3 text-muted">{fmtBytes(b.size_bytes)}</td>
                      <td className="py-3 pr-3 text-muted">{fmtDate(b.created_at)}</td>
                      <td className="py-3">
                        <div className="flex flex-wrap justify-end gap-2">
                          {canCreate ? <button type="button" className={btn} disabled={act.busy} onClick={() => doVerify(b)} aria-label={`Verify backup ${b.label || b.id}`}>Verify</button> : null}
                          {canRestore ? <button type="button" className={btn} disabled={act.busy} onClick={() => doRestore(b)} aria-label={`Restore backup ${b.label || b.id} to scratch`}>Restore to scratch</button> : null}
                          {canManage ? <button type="button" className={btnDanger} disabled={act.busy} onClick={() => setDeleting(b)} aria-label={`Delete backup ${b.label || b.id}`}>Delete</button> : null}
                        </div>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : null}
          {list.hasMore ? <button type="button" className={`${btn} mt-4`} onClick={list.loadMore} disabled={list.loadingMore}>{list.loadingMore ? "Loading…" : "Load more"}</button> : null}
        </Card>
        <Retention canManage={canManage} onRotated={list.reload} />
      </div>
      <CreateBackup open={creating} onClose={() => setCreating(false)} onDone={list.reload} />
      <DeleteBackup b={deleting} onClose={() => setDeleting(null)} onDone={list.reload} />
    </>
  );
}

function Report({ r, onClose }: { r: { kind: "verify"; v: BackupVerifyOut } | { kind: "restore"; v: RestoreOut }; onClose: () => void }) {
  const counts = r.kind === "verify" ? r.v.restored_counts : r.v.restored_counts;
  return (
    <Card title={r.kind === "verify" ? "Verification result" : "Restore result"} actions={<button type="button" className={btn} onClick={onClose}>Dismiss</button>}>
      <div role="status" className="space-y-2 text-sm">
        <p>{r.v.ok ? <Badge tone="ok">{r.kind === "verify" ? "Row counts match" : "Restored"}</Badge> : <Badge tone="bad">{r.kind === "verify" ? "Mismatch" : "Failed"}</Badge>}</p>
        {r.v.detail ? <p className="text-muted">{r.v.detail}</p> : null}
        {r.kind === "restore" && r.v.restored_path ? <p className="break-all text-xs">Scratch file: <span className="font-mono">{r.v.restored_path}</span></p> : null}
        {r.kind === "verify" && Object.keys(r.v.mismatches).length > 0 ? (
          <ul className="text-xs text-danger">{Object.entries(r.v.mismatches).map(([t, [a, b]]) => <li key={t}>{t}: expected {a}, restored {b}</li>)}</ul>
        ) : null}
        <p className="text-xs text-muted">{Object.keys(counts).length} tables, {Object.values(counts).reduce((a, b) => a + b, 0)} rows restored.</p>
      </div>
    </Card>
  );
}

function Retention({ canManage, onRotated }: { canManage: boolean; onRotated: () => void }) {
  const ret = useQuery((s) => extra.backups.retention(s));
  const [last, setLast] = useState<string | null>(null);
  const [days, setDays] = useState<string | null>(null);
  const act = useAction();
  const [msg, setMsg] = useState<string | null>(null);
  const keepLast = last ?? (ret.data ? String(ret.data.keep_last) : "");
  const keepDays = days ?? (ret.data?.keep_days != null ? String(ret.data.keep_days) : "");
  async function save(e: FormEvent) {
    e.preventDefault();
    setMsg(null);
    if (await act.run(() => extra.backups.setRetention({ keep_last: Number(keepLast), keep_days: keepDays.trim() === "" ? null : Number(keepDays) }))) {
      setLast(null); setDays(null); setMsg("Retention saved."); ret.reload();
    }
  }
  async function rotate() {
    setMsg(null);
    await act.run(async () => { const r = await extra.backups.rotate(); setMsg(`Rotation applied: ${r.deleted.length} deleted, ${r.kept} kept.`); onRotated(); });
  }
  return (
    <Card title="Retention">
      <ErrorNote message={ret.error ?? act.error} onRetry={ret.error ? ret.reload : undefined} />
      {ret.loading && !ret.data ? <Loading label="Loading retention" /> : null}
      {ret.data ? (
        <form onSubmit={save} className="flex flex-wrap items-end gap-3">
          <fieldset disabled={!canManage || act.busy} className="flex flex-wrap items-end gap-3">
            <Field label="Keep last">{(id) => <input id={id} type="number" min={1} max={1000} required value={keepLast} onChange={(e) => setLast(e.target.value)} className={`${inputCls} w-28`} />}</Field>
            <Field label="Keep days" hint="Empty = no age limit.">{(id) => <input id={id} type="number" min={1} max={3650} value={keepDays} onChange={(e) => setDays(e.target.value)} className={`${inputCls} w-28`} />}</Field>
            <button type="submit" className={btnPrimary}>Save retention</button>
            <button type="button" className={btn} onClick={rotate}>Apply now</button>
          </fieldset>
        </form>
      ) : null}
      {!canManage ? <p className="mt-2 text-xs text-muted">Changing retention requires backups:manage.</p> : null}
      {msg ? <p role="status" className="mt-2 text-sm text-ok">{msg}</p> : null}
    </Card>
  );
}

function CreateBackup({ open, onClose, onDone }: { open: boolean; onClose: () => void; onDone: () => void }) {
  const act = useAction();
  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    const kind = f.get("kind") === "postgres" ? "postgres" : "sqlite";
    if (await act.run(() => extra.backups.create({ label: String(f.get("label") ?? "").trim(), kind, encrypt: f.get("encrypt") === "on" }))) { onDone(); onClose(); }
  }
  return (
    <Modal open={open} title="Create backup" onClose={() => { act.clear(); onClose(); }}>
      <form onSubmit={submit} className="space-y-4">
        <ErrorNote message={act.error} />
        <Field label="Label">{(id) => <input id={id} name="label" maxLength={120} className={inputCls} placeholder="e.g. before upgrade" />}</Field>
        <Field label="Kind" hint="Postgres backup scripts exist but are unverified here; expect an unavailable result without a Postgres database.">
          {(id) => <select id={id} name="kind" className={inputCls}><option value="sqlite">SQLite online backup</option><option value="postgres">Postgres (unverified)</option></select>}
        </Field>
        <label className="flex items-center gap-2 text-sm"><input type="checkbox" name="encrypt" defaultChecked className="size-6 accent-[var(--color-accent)]" />Encrypt the backup file</label>
        <div className="flex justify-end gap-2">
          <button type="button" className={btn} onClick={onClose}>Cancel</button>
          <button type="submit" className={btnPrimary} disabled={act.busy}>{act.busy ? "Creating…" : "Create backup"}</button>
        </div>
      </form>
    </Modal>
  );
}

function DeleteBackup({ b, onClose, onDone }: { b: BackupOut | null; onClose: () => void; onDone: () => void }) {
  const act = useAction();
  return (
    <Modal open={b !== null} title="Delete backup" onClose={() => { act.clear(); onClose(); }}>
      {b ? (
        <div className="space-y-4">
          <ErrorNote message={act.error} />
          <p className="text-sm">Permanently delete <strong>{b.label || b.id}</strong>? A deleted backup cannot be restored.</p>
          <div className="flex justify-end gap-2">
            <button type="button" className={btn} onClick={onClose}>Cancel</button>
            <button type="button" className={btnDanger} disabled={act.busy} onClick={async () => { if (await act.run(() => extra.backups.remove(b.id))) { onDone(); onClose(); } }}>{act.busy ? "Deleting…" : "Delete backup"}</button>
          </div>
        </div>
      ) : null}
    </Modal>
  );
}
