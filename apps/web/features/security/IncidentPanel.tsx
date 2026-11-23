"use client";
import { useState } from "react";
import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { Card, CardHeader } from "@/components/ui/Card";
import { Dialog } from "@/components/ui/Dialog";
import { EmptyState } from "@/components/ui/EmptyState";
import { Table, TBody, Td, Th, THead, Tr } from "@/components/ui/Table";
import { useToast } from "@/components/ui/Toast";
import { extApi, type Lockout } from "@/features/settings/extApi";
import { SessionTable } from "@/features/settings/SessionsCard";
import { Async } from "@/features/settings/shared";
import { api } from "@/lib/api/endpoints";
import { useApiQuery, usePolling } from "@/lib/api/hooks/use-polling";
import { formatDateTime, formatRelative } from "@/lib/format";
import { can, securityApi, toErr } from "./api";

function StopStatus({ onGoToStop }: { onGoToStop: () => void }) {
  const q = usePolling((s) => securityApi.stop(s), { intervalMs: 10000 });
  const st = q.data;
  return (
    <Card>
      <CardHeader title="Emergency stop" description="The STOP switch halts execution tenant-wide. Engage or release it from the Overview tab."
        actions={<Button size="sm" onClick={onGoToStop}>Open STOP controls</Button>} />
      {st ? (
        <p role="status" className="text-sm">
          <Badge tone={st.active ? "danger" : "ok"}>{st.active ? "STOP engaged" : "running normally"}</Badge>
          {st.active && <span className="ml-2 text-muted">{st.reason}{st.engaged_at ? ` · since ${formatDateTime(st.engaged_at)}` : ""}</span>}
        </p>
      ) : q.error ? <p role="alert" className="text-sm text-danger">Could not read STOP state: {toErr(q.error).message}</p> : <p className="text-sm text-muted">Loading STOP state...</p>}
    </Card>
  );
}

function Lockouts() {
  const q = useApiQuery((s) => extApi.lockouts(s), []);
  const { toast } = useToast();
  const [busy, setBusy] = useState<string | null>(null);
  async function clear(l: Lockout) {
    setBusy(l.id);
    try { await extApi.clearLockout(l.id); toast("Lockout cleared (audited).", "ok"); await q.refetch(); }
    catch (e) { toast(toErr(e).message, "error"); } finally { setBusy(null); }
  }
  return (
    <Card>
      <CardHeader title="Login lockouts" description="Accounts and addresses throttled after repeated failed sign-ins. Clearing one is recorded in the audit log."
        actions={<Button size="sm" variant="ghost" onClick={() => void q.refetch()}>Refresh</Button>} />
      <Async q={q} label="Lockouts">
        {(rows) => rows.length === 0 ? <EmptyState title="No active lockouts" /> : (
          <Table caption="Login lockouts">
            <THead><Tr><Th>Account</Th><Th>IP</Th><Th>Failures</Th><Th>Locked until</Th><Th><span className="sr-only">Actions</span></Th></Tr></THead>
            <TBody>
              {rows.map((l) => (
                <Tr key={l.id}>
                  <Td>{l.email ?? "unknown"}</Td><Td className="font-mono text-xs">{l.ip ?? "unknown"}</Td><Td className="tabular-nums">{l.failures}</Td>
                  <Td>{l.locked_until ? <span title={formatDateTime(l.locked_until)}>{formatRelative(l.locked_until)}</span> : "not locked"}</Td>
                  <Td><Button size="sm" loading={busy === l.id} onClick={() => void clear(l)}>Clear</Button></Td>
                </Tr>
              ))}
            </TBody>
          </Table>
        )}
      </Async>
    </Card>
  );
}

function UserSessions() {
  const users = useApiQuery((s) => api.users.list({ limit: 100 }, s), []);
  const [uid, setUid] = useState("");
  const sess = useApiQuery((s) => extApi.userSessions(uid, s), [uid], { enabled: uid !== "" });
  const { toast } = useToast();
  const [confirm, setConfirm] = useState(false);
  const [busy, setBusy] = useState<string | null>(null);

  async function revokeOne(id: string) {
    setBusy(id);
    try { await extApi.revokeSession(id); toast("Session revoked.", "ok"); await sess.refetch(); }
    catch (e) { toast(toErr(e).message, "error"); } finally { setBusy(null); }
  }
  async function revokeAll() {
    setBusy("all");
    try { await extApi.revokeAll(uid); toast("All sessions revoked for this user.", "ok"); setConfirm(false); await sess.refetch(); }
    catch (e) { toast(toErr(e).message, "error"); setConfirm(false); } finally { setBusy(null); }
  }
  const user = users.data?.items.find((u) => u.id === uid);
  return (
    <Card>
      <CardHeader title="User sessions" description="Inspect a user's signed-in devices and revoke access during an incident." />
      <Async q={users} label="Users">
        {(page) => (
          <div className="space-y-3">
            <label className="flex max-w-sm flex-col gap-1 text-xs font-medium text-muted">User
              <select value={uid} onChange={(e) => setUid(e.target.value)} className="h-10 rounded-lg border border-line-strong bg-bg-2 px-2 text-sm font-normal text-text">
                <option value="">Select a user</option>
                {page.items.map((u) => <option key={u.id} value={u.id}>{u.display_name} ({u.email})</option>)}
              </select>
            </label>
            {uid === "" ? <p className="text-sm text-muted">Choose a user to see their sessions.</p> : (
              <Async q={sess} label="Sessions">
                {(rows) => (
                  <div className="space-y-3">
                    <SessionTable rows={rows} onRevoke={(s) => void revokeOne(s.id)} busyId={busy} />
                    <Button variant="danger" size="sm" disabled={rows.every((r) => r.revoked)} onClick={() => setConfirm(true)}>Revoke all sessions</Button>
                  </div>
                )}
              </Async>
            )}
          </div>
        )}
      </Async>
      <Dialog open={confirm} onClose={() => setConfirm(false)} title="Revoke all sessions" description={`${user?.display_name ?? "This user"} will be signed out everywhere, including this browser if it is their own account.`}
        footer={<><Button variant="ghost" onClick={() => setConfirm(false)}>Cancel</Button><Button variant="danger" loading={busy === "all"} onClick={() => void revokeAll()}>Revoke all</Button></>} />
    </Card>
  );
}

export function IncidentPanel({ perms, onGoToStop }: { perms: readonly string[] | undefined; onGoToStop: () => void }) {
  const canManage = can(perms, "users:manage");
  return (
    <div className="space-y-4">
      <StopStatus onGoToStop={onGoToStop} />
      {canManage ? <><Lockouts /><UserSessions /></> : (
        <Card><CardHeader title="Account incident controls" /><p className="text-sm text-muted">Reviewing lockouts and revoking user sessions needs the users:manage permission.</p></Card>
      )}
    </div>
  );
}
