"use client";
import { useState } from "react";
import { Badge, type BadgeTone } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { Card, CardHeader } from "@/components/ui/Card";
import { Dialog } from "@/components/ui/Dialog";
import { EmptyState } from "@/components/ui/EmptyState";
import { Field, Input } from "@/components/ui/Input";
import { Table, TBody, Td, Th, THead, Tr } from "@/components/ui/Table";
import { useToast } from "@/components/ui/Toast";
import { useApiQuery } from "@/lib/api/hooks/use-polling";
import { formatDateTime, formatNumber } from "@/lib/format";
import { AVAIL_NOTE, extApi, type Backup } from "./extApi";
import { Async, can, errMessage, READ_ONLY_NOTE, Toggle } from "./shared";

const tone: Record<Backup["status"], BadgeTone> = { running: "accent", completed: "ok", verified: "ok", failed: "danger", deleted: "neutral" };
const bytes = (n: number | null) => (n === null ? "unknown" : n < 1024 ** 2 ? `${(n / 1024).toFixed(1)} KiB` : `${(n / 1024 ** 2).toFixed(1)} MiB`);

function CreateBackup({ open, onClose, onCreated }: { open: boolean; onClose: () => void; onCreated: () => void }) {
  const { toast } = useToast();
  const [lbl, setLbl] = useState("");
  const [kind, setKind] = useState<"sqlite" | "postgres">("sqlite");
  const [encrypt, setEncrypt] = useState(true);
  const [busy, setBusy] = useState(false);
  async function create() {
    setBusy(true);
    try {
      const b = await extApi.createBackup({ label: lbl.trim(), kind, encrypt });
      toast(b.status === "failed" ? `Backup failed: ${b.error ?? "unknown error"}` : `Backup ${b.status}. Availability: ${AVAIL_NOTE[b.availability]}.`, b.status === "failed" ? "error" : "ok");
      onClose(); onCreated();
    } catch (e) { toast(errMessage(e), "error"); } finally { setBusy(false); }
  }
  return (
    <Dialog open={open} onClose={onClose} title="Create backup" description="Takes an online snapshot of the database."
      footer={<><Button variant="ghost" onClick={onClose}>Cancel</Button><Button variant="primary" loading={busy} onClick={() => void create()}>Create backup</Button></>}>
      <div className="space-y-3">
        <Field label="Label">{(p) => <Input {...p} maxLength={120} value={lbl} onChange={(e) => setLbl(e.target.value)} />}</Field>
        <label className="flex flex-col gap-1 text-xs font-medium text-muted">Database
          <select value={kind} onChange={(e) => setKind(e.target.value as "sqlite" | "postgres")} className="h-10 rounded-lg border border-line-strong bg-bg-2 px-2 text-sm font-normal text-text">
            <option value="sqlite">SQLite (online backup, restore-tested)</option>
            <option value="postgres">Postgres (scripts only, unverified)</option>
          </select>
        </label>
        <Toggle checked={encrypt} onChange={setEncrypt} label="Encrypt backup file" hint="Key is derived from server configuration and never stored in the file." />
      </div>
    </Dialog>
  );
}

function Restore({ b, onClose, onDone }: { b: Backup | null; onClose: () => void; onDone: () => void }) {
  const { toast } = useToast();
  const [target, setTarget] = useState<"scratch" | "in_place">("scratch");
  const [approval, setApproval] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  async function go() {
    if (!b) return;
    setBusy(true); setErr(null);
    try {
      const r = await extApi.restoreBackup(b.id, { target, approval_id: target === "in_place" ? approval.trim() : null });
      toast(r.ok ? `Restore ok (${target}).${r.restored_path ? ` Written to ${r.restored_path}.` : ""}` : `Restore reported a problem: ${r.detail}`, r.ok ? "ok" : "error");
      onClose(); onDone();
    } catch (e) { setErr(errMessage(e)); } finally { setBusy(false); }
  }
  return (
    <Dialog open={b !== null} onClose={onClose} title="Restore backup" description={b ? `${b.label || "Unlabelled"} from ${formatDateTime(b.created_at)}` : undefined}
      footer={<><Button variant="ghost" onClick={onClose}>Cancel</Button>
        <Button variant={target === "in_place" ? "danger" : "primary"} loading={busy} disabled={target === "in_place" && !approval.trim()} onClick={() => void go()}>Restore</Button></>}>
      <div className="space-y-3">
        <fieldset className="space-y-2">
          <legend className="text-xs font-medium text-muted">Target</legend>
          <label className="flex items-start gap-2 text-sm"><input type="radio" name="rt" checked={target === "scratch"} onChange={() => setTarget("scratch")} className="mt-1 accent-accent" /><span>Scratch copy <span className="block text-xs text-muted">Writes a new file. The live database is not touched.</span></span></label>
          <label className="flex items-start gap-2 text-sm"><input type="radio" name="rt" checked={target === "in_place"} onChange={() => setTarget("in_place")} className="mt-1 accent-accent" /><span>In place <span className="block text-xs text-muted">Replaces the live database. Requires STOP to be engaged and an approval bound to the action backup.restore.</span></span></label>
        </fieldset>
        {target === "in_place" && <Field label="Approval ID" hint="Request it in Security, then have another approver approve it.">{(p) => <Input {...p} className="font-mono" value={approval} onChange={(e) => setApproval(e.target.value)} />}</Field>}
        {err && <p role="alert" className="text-sm text-danger">{err}</p>}
      </div>
    </Dialog>
  );
}

function RetentionCard({ canManage, onRotated }: { canManage: boolean; onRotated: () => void }) {
  const q = useApiQuery((s) => extApi.retention(s), []);
  const { toast } = useToast();
  const [last, setLast] = useState<string | null>(null);
  const [days, setDays] = useState<string | null>(null);
  const [busy, setBusy] = useState<"save" | "rotate" | null>(null);
  const keepLast = last ?? String(q.data?.keep_last ?? "");
  const keepDays = days ?? (q.data?.keep_days == null ? "" : String(q.data.keep_days));
  const kl = Number(keepLast);
  const kd = Number(keepDays);
  const valid = Number.isInteger(kl) && kl >= 1 && kl <= 1000 && (keepDays === "" || (Number.isInteger(kd) && kd >= 1 && kd <= 3650));
  async function save() {
    setBusy("save");
    try { await extApi.saveRetention({ keep_last: kl, keep_days: keepDays === "" ? null : kd }); toast("Retention saved.", "ok"); setLast(null); setDays(null); await q.refetch(); }
    catch (e) { toast(errMessage(e), "error"); } finally { setBusy(null); }
  }
  async function rotate() {
    setBusy("rotate");
    try { const r = await extApi.rotate(); toast(`Rotation applied: ${r.deleted.length} deleted, ${r.kept} kept.`, "ok"); onRotated(); }
    catch (e) { toast(errMessage(e), "error"); } finally { setBusy(null); }
  }
  return (
    <Card>
      <CardHeader title="Retention" description="Older backups beyond these limits are deleted when rotation runs." />
      <Async q={q} label="Retention">
        {() => (
          <form onSubmit={(e) => { e.preventDefault(); void save(); }} className="flex flex-wrap items-end gap-3">
            <Field label="Keep last (count)">{(p) => <Input {...p} className="w-32" inputMode="numeric" disabled={!canManage} value={keepLast} onChange={(e) => setLast(e.target.value)} />}</Field>
            <Field label="Keep days (optional)">{(p) => <Input {...p} className="w-32" inputMode="numeric" disabled={!canManage} value={keepDays} onChange={(e) => setDays(e.target.value)} />}</Field>
            {canManage ? <>
              <Button type="submit" variant="primary" loading={busy === "save"} disabled={!valid}>Save</Button>
              <Button onClick={() => void rotate()} loading={busy === "rotate"}>Apply retention now</Button>
            </> : <p className="text-xs text-muted">{READ_ONLY_NOTE}</p>}
          </form>
        )}
      </Async>
    </Card>
  );
}

export function BackupsPanel({ perms }: { perms: string[] }) {
  const read = can(perms, "backups:read");
  const q = useApiQuery((s) => extApi.backups(s), [], { enabled: read });
  const { toast } = useToast();
  const [creating, setCreating] = useState(false);
  const [restoring, setRestoring] = useState<Backup | null>(null);
  const [busy, setBusy] = useState<string | null>(null);

  if (!read) return <EmptyState title="Not available for your role" description="Viewing backups needs the backups:read permission." />;

  async function verify(b: Backup) {
    setBusy(b.id);
    try {
      const r = await extApi.verifyBackup(b.id);
      const mm = Object.keys(r.mismatches).length;
      toast(r.ok ? "Verified: restored row counts match the backup." : `Verification failed${mm ? `: ${mm} table(s) differ` : ""}. ${r.detail}`, r.ok ? "ok" : "error");
      await q.refetch();
    } catch (e) { toast(errMessage(e), "error"); } finally { setBusy(null); }
  }
  async function remove(b: Backup) {
    setBusy(b.id);
    try { await extApi.deleteBackup(b.id); toast("Backup deleted.", "ok"); await q.refetch(); }
    catch (e) { toast(errMessage(e), "error"); } finally { setBusy(null); }
  }
  return (
    <div className="space-y-4">
      <Card>
        <CardHeader title="Backups" description="Backups are restore-tested only when you run Verify; a backup is never assumed good."
          actions={can(perms, "backups:create") && <Button size="sm" variant="primary" onClick={() => setCreating(true)}>Create backup</Button>} />
        <Async q={q} label="Backups">
          {(page) => page.items.length === 0 ? <EmptyState title="No backups yet" description="Create one to protect the current database state." /> : (
            <Table caption="Backups">
              <THead><Tr><Th>Backup</Th><Th>Status</Th><Th>Size</Th><Th>Rows</Th><Th><span className="sr-only">Actions</span></Th></Tr></THead>
              <TBody>
                {page.items.filter((b) => b.status !== "deleted").map((b) => (
                  <Tr key={b.id}>
                    <Td>
                      <div className="font-medium">{b.label || "Unlabelled"}</div>
                      <div className="text-xs text-muted">{formatDateTime(b.created_at)} · {b.kind}{b.encrypted ? " · encrypted" : " · not encrypted"}</div>
                      {b.availability !== "available" && <div className="text-xs text-warm">{AVAIL_NOTE[b.availability]}</div>}
                      {b.error && <div className="text-xs text-danger">{b.error}</div>}
                      {b.sha256 && <div className="font-mono text-[11px] text-muted" title={b.sha256}>sha256 {b.sha256.slice(0, 16)}</div>}
                    </Td>
                    <Td><Badge tone={tone[b.status]}>{b.status}</Badge>{b.verified_at && <div className="mt-1 text-xs text-muted">{formatDateTime(b.verified_at)}</div>}</Td>
                    <Td className="tabular-nums">{bytes(b.size_bytes)}</Td>
                    <Td className="tabular-nums">{formatNumber(Object.values(b.table_counts).reduce((a, c) => a + c, 0))}</Td>
                    <Td>
                      <div className="flex flex-wrap gap-2">
                        {can(perms, "backups:create") && <Button size="sm" loading={busy === b.id} disabled={b.status === "failed" || b.status === "running"} onClick={() => void verify(b)}>Verify</Button>}
                        {can(perms, "backups:restore") && <Button size="sm" disabled={b.status === "failed" || b.status === "running"} onClick={() => setRestoring(b)}>Restore</Button>}
                        {can(perms, "backups:manage") && <Button size="sm" variant="danger" disabled={busy === b.id} onClick={() => void remove(b)}>Delete</Button>}
                      </div>
                    </Td>
                  </Tr>
                ))}
              </TBody>
            </Table>
          )}
        </Async>
      </Card>
      <RetentionCard canManage={can(perms, "backups:manage")} onRotated={() => void q.refetch()} />
      <CreateBackup open={creating} onClose={() => setCreating(false)} onCreated={() => void q.refetch()} />
      <Restore b={restoring} onClose={() => setRestoring(null)} onDone={() => void q.refetch()} />
    </div>
  );
}
