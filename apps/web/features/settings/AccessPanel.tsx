"use client";
import { useState } from "react";
import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { Card, CardHeader } from "@/components/ui/Card";
import { Dialog } from "@/components/ui/Dialog";
import { EmptyState, ErrorState } from "@/components/ui/EmptyState";
import { LoadingState } from "@/components/ui/Skeleton";
import { Field, Input } from "@/components/ui/Input";
import { Table, TBody, Td, Th, THead, Tr } from "@/components/ui/Table";
import { useToast } from "@/components/ui/Toast";
import { api } from "@/lib/api/endpoints";
import { useCursorList } from "@/lib/api/hooks/use-cursor-list";
import { useApiQuery } from "@/lib/api/hooks/use-polling";
import type { RoleOut, UserOut } from "@/lib/api/types";
import { formatRelative } from "@/lib/format";
import { RoleEditor } from "./RoleEditor";
import { Async, can, errMessage, errRequestId } from "./shared";

function RoleChecks({ roles, value, onChange, disabled }: { roles: RoleOut[]; value: string[]; onChange: (v: string[]) => void; disabled?: boolean }) {
  return (
    <fieldset className="space-y-1.5" disabled={disabled}>
      <legend className="text-xs font-medium text-muted">Roles</legend>
      {roles.map((r) => (
        <label key={r.name} className="flex items-start gap-2 text-sm">
          <input type="checkbox" className="mt-0.5 size-4 accent-accent" checked={value.includes(r.name)} onChange={(e) => onChange(e.target.checked ? [...value, r.name] : value.filter((x) => x !== r.name))} />
          <span><span className="font-medium">{r.name}</span>{r.description && <span className="block text-xs text-muted">{r.description}</span>}</span>
        </label>
      ))}
    </fieldset>
  );
}

function CreateUser({ open, onClose, roles, onCreated }: { open: boolean; onClose: () => void; roles: RoleOut[]; onCreated: () => void }) {
  const { toast } = useToast();
  const [email, setEmail] = useState("");
  const [name, setName] = useState("");
  const [pw, setPw] = useState("");
  const [sel, setSel] = useState<string[]>([]);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const emailOk = /^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(email);
  const valid = emailOk && name.trim().length > 0 && pw.length >= 10;
  async function create() {
    setBusy(true);
    setErr(null);
    try {
      await api.users.create({ email: email.trim(), display_name: name.trim(), password: pw, roles: sel.length ? sel : undefined });
      toast("User created", "ok");
      setEmail(""); setName(""); setPw(""); setSel([]);
      onCreated();
      onClose();
    } catch (e) {
      setErr(errMessage(e));
    } finally {
      setBusy(false);
    }
  }
  return (
    <Dialog open={open} onClose={onClose} title="Add user" description="Creates a user in this workspace. Share the initial password through a secure channel."
      footer={<><Button onClick={onClose}>Cancel</Button><Button variant="primary" loading={busy} disabled={!valid} onClick={() => void create()}>Create user</Button></>}>
      <div className="space-y-3">
        <Field label="Email" error={email && !emailOk ? "Enter a valid email." : null}>{(p) => <Input {...p} type="email" autoComplete="off" value={email} onChange={(e) => setEmail(e.target.value)} />}</Field>
        <Field label="Display name">{(p) => <Input {...p} value={name} onChange={(e) => setName(e.target.value)} />}</Field>
        <Field label="Initial password" hint="At least 10 characters." error={pw && pw.length < 10 ? "Too short." : null}>{(p) => <Input {...p} type="password" autoComplete="new-password" value={pw} onChange={(e) => setPw(e.target.value)} />}</Field>
        <RoleChecks roles={roles} value={sel} onChange={setSel} />
        {err && <p role="alert" className="text-sm text-danger">{err}</p>}
      </div>
    </Dialog>
  );
}

function EditRoles({ user, roles, onClose, onSaved }: { user: UserOut | null; roles: RoleOut[]; onClose: () => void; onSaved: () => void }) {
  const { toast } = useToast();
  const [sel, setSel] = useState<string[]>([]);
  const [prev, setPrev] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  if (user && prev !== user.id) { setPrev(user.id); setSel(user.roles); setErr(null); }
  async function save() {
    if (!user) return;
    setBusy(true);
    setErr(null);
    try {
      await api.rbac.setUserRoles(user.id, { roles: sel });
      toast("Roles updated", "ok");
      onSaved();
      onClose();
    } catch (e) {
      setErr(errMessage(e));
    } finally {
      setBusy(false);
    }
  }
  return (
    <Dialog open={user !== null} onClose={onClose} title={`Roles for ${user?.display_name ?? ""}`} description="The server rejects removing the last owner or granting permissions you lack."
      footer={<><Button onClick={onClose}>Cancel</Button><Button variant="primary" loading={busy} onClick={() => void save()}>Save roles</Button></>}>
      <RoleChecks roles={roles} value={sel} onChange={setSel} />
      {err && <p role="alert" className="mt-3 text-sm text-danger">{err}</p>}
    </Dialog>
  );
}

function Users({ perms, roles }: { perms: string[]; roles: RoleOut[] }) {
  const { toast } = useToast();
  const canManage = can(perms, "users:manage");
  const canRoles = can(perms, "rbac:manage");
  const list = useCursorList((cursor, s) => api.users.list({ cursor, limit: 50 }, s), (u) => u.id, []);
  const [adding, setAdding] = useState(false);
  const [editing, setEditing] = useState<UserOut | null>(null);
  const [busyId, setBusyId] = useState<string | null>(null);
  async function toggle(u: UserOut) {
    setBusyId(u.id);
    try {
      await api.users.update(u.id, { is_active: !u.is_active });
      toast(u.is_active ? "User deactivated" : "User reactivated", "ok");
      await list.reload();
    } catch (e) {
      toast(errMessage(e), "error");
    } finally {
      setBusyId(null);
    }
  }
  return (
    <Card>
      <CardHeader title="Users" description="Deactivation takes effect immediately." actions={canManage && <Button size="sm" variant="primary" onClick={() => setAdding(true)}>Add user</Button>} />
      {list.error && list.items.length === 0 ? (
        <ErrorState title="Could not load users" message={errMessage(list.error)} requestId={errRequestId(list.error)} onRetry={() => void list.reload()} />
      ) : list.loading ? <LoadingState label="Loading users" /> : list.items.length === 0 ? <EmptyState title="No users" /> : (
        <>
          <Table caption="Users">
            <THead><Tr><Th>User</Th><Th>Roles</Th><Th>Last login</Th><Th>Status</Th>{(canManage || canRoles) && <Th><span className="sr-only">Actions</span></Th>}</Tr></THead>
            <TBody>
              {list.items.map((u) => (
                <Tr key={u.id}>
                  <Td><p className="font-medium">{u.display_name}</p><p className="text-xs text-muted">{u.email}</p></Td>
                  <Td><div className="flex flex-wrap gap-1">{u.roles.length ? u.roles.map((r) => <Badge key={r} tone="accent">{r}</Badge>) : <span className="text-xs text-muted">none</span>}</div></Td>
                  <Td className="text-muted">{u.last_login_at ? formatRelative(u.last_login_at) : "never"}</Td>
                  <Td><Badge tone={u.is_active ? "ok" : "neutral"}>{u.is_active ? "active" : "inactive"}</Badge></Td>
                  {(canManage || canRoles) && (
                    <Td className="whitespace-nowrap text-right">
                      {canRoles && <Button size="sm" variant="ghost" onClick={() => setEditing(u)}>Roles</Button>}
                      {canManage && <Button size="sm" variant="ghost" disabled={busyId === u.id} onClick={() => void toggle(u)}>{u.is_active ? "Deactivate" : "Reactivate"}</Button>}
                    </Td>
                  )}
                </Tr>
              ))}
            </TBody>
          </Table>
          {list.error && <p role="alert" className="mt-2 text-sm text-danger">{errMessage(list.error)}</p>}
          {list.hasMore && <div className="mt-3"><Button size="sm" loading={list.loadingMore} onClick={() => void list.loadMore()}>Load more</Button></div>}
        </>
      )}
      <CreateUser open={adding} onClose={() => setAdding(false)} roles={roles} onCreated={() => void list.reload()} />
      <EditRoles user={editing} roles={roles} onClose={() => setEditing(null)} onSaved={() => void list.reload()} />
    </Card>
  );
}

export function AccessPanel({ perms }: { perms: string[] }) {
  const canUsers = can(perms, "users:read");
  const canRbac = can(perms, "rbac:read");
  const roles = useApiQuery((s) => api.rbac.roles(s), [], { enabled: canRbac });
  if (!canUsers && !canRbac) {
    return <EmptyState title="Not available for your role" description="Viewing users and roles needs the users:read or rbac:read permission." />;
  }
  return (
    <div className="space-y-4">
      {canUsers && (canRbac ? <Async q={roles} label="Roles">{(r) => <Users perms={perms} roles={r} />}</Async> : <Users perms={perms} roles={[]} />)}
      {canRbac && <Async q={roles} label="Roles">{(r) => <RoleEditor roles={r} myPerms={perms} onChanged={() => void roles.refetch()} />}</Async>}
    </div>
  );
}
