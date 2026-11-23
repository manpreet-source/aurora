"use client";

import { useState, type FormEvent } from "react";
import { api, extra, newIdempotencyKey } from "@/lib/api";
import { useAction, useCursorQuery, useQuery } from "@/lib/hooks";
import { useCan, useSession } from "@/components/session";
import { Badge, btn, btnDanger, btnPrimary, Card, Denied, Empty, ErrorNote, Field, fmtDate, inputCls, Loading, Modal, PageHeader } from "@/components/ui";
import type { UserOut } from "@aurora/api";

export function UsersView() {
  const canRead = useCan("users:read");
  const canManage = useCan("users:manage");
  const me = useSession();
  const [q, setQ] = useState("");
  const [applied, setApplied] = useState("");
  const [creating, setCreating] = useState(false);
  const [selected, setSelected] = useState<UserOut | null>(null);
  const list = useCursorQuery((cursor, s) => api.users.list({ limit: 25, cursor, q: applied || undefined }, s), [applied], canRead);

  if (!canRead) return <><PageHeader title="Users" intro="Accounts in your tenant." /><Denied need="users:read" /></>;

  return (
    <>
      <PageHeader
        title="Users"
        intro="Accounts in your tenant. Deactivating a user blocks sign-in; roles decide what they can do."
        actions={canManage ? <button type="button" className={btnPrimary} onClick={() => setCreating(true)}>Create user</button> : null}
      />
      <div className="space-y-6">
        <Card>
          <form
            role="search"
            className="mb-4 flex flex-wrap gap-2"
            onSubmit={(e) => {
              e.preventDefault();
              setApplied(q.trim());
            }}
          >
            <label htmlFor="user-search" className="sr-only">Search users by email or name</label>
            <input id="user-search" value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search email or name" className={`${inputCls} max-w-xs`} />
            <button type="submit" className={btn}>Search</button>
            {applied ? <button type="button" className={btn} onClick={() => { setQ(""); setApplied(""); }}>Clear</button> : null}
          </form>
          <ErrorNote message={list.error} onRetry={list.reload} />
          {list.loading ? <Loading label="Loading users" /> : null}
          {!list.loading && !list.error && list.items.length === 0 ? (
            <Empty title={applied ? "No users match that search" : "No users yet"}>{applied ? "Try a different term." : "Create the first user for this tenant."}</Empty>
          ) : null}
          {list.items.length > 0 ? (
            <div className="relative overflow-x-auto">
              <table className="w-full min-w-[40rem] text-left text-sm">
                <caption className="sr-only">Users in {me.tenant.name}</caption>
                <thead className="text-xs uppercase tracking-wide text-muted">
                  <tr>
                    <th scope="col" className="py-2 pr-3">User</th>
                    <th scope="col" className="py-2 pr-3">Roles</th>
                    <th scope="col" className="py-2 pr-3">Status</th>
                    <th scope="col" className="py-2 pr-3">Last sign-in</th>
                    <th scope="col" className="py-2"><span className="sr-only">Actions</span></th>
                  </tr>
                </thead>
                <tbody>
                  {list.items.map((u) => (
                    <tr key={u.id} className="border-t border-line align-top">
                      <td className="py-3 pr-3">
                        <div className="font-medium">{u.display_name}{u.id === me.user.id ? <span className="ml-2 text-xs text-muted">(you)</span> : null}</div>
                        <div className="break-all text-xs text-muted">{u.email}</div>
                      </td>
                      <td className="py-3 pr-3"><div className="flex flex-wrap gap-1">{u.roles.length ? u.roles.map((r) => <Badge key={r} tone="info">{r}</Badge>) : <span className="text-muted">none</span>}</div></td>
                      <td className="py-3 pr-3">{u.is_active ? <Badge tone="ok">Active</Badge> : <Badge tone="bad">Deactivated</Badge>}</td>
                      <td className="py-3 pr-3 text-muted">{fmtDate(u.last_login_at)}</td>
                      <td className="py-3 text-right"><button type="button" className={btn} onClick={() => setSelected(u)} aria-label={`Manage ${u.display_name}`}>Manage</button></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : null}
          {list.hasMore ? <button type="button" className={`${btn} mt-4`} onClick={list.loadMore} disabled={list.loadingMore}>{list.loadingMore ? "Loading…" : "Load more"}</button> : null}
        </Card>
        {canManage ? <Lockouts /> : null}
      </div>
      <CreateUser open={creating} onClose={() => setCreating(false)} onDone={list.reload} />
      <ManageUser user={selected} onClose={() => setSelected(null)} onChanged={list.reload} canManage={canManage} />
    </>
  );
}

function CreateUser({ open, onClose, onDone }: { open: boolean; onClose: () => void; onDone: () => void }) {
  const roles = useQuery((s) => api.rbac.roles(s), [], open);
  const act = useAction();
  const [picked, setPicked] = useState<string[]>([]);
  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    const ok = await act.run(() =>
      api.users.create(
        { email: String(f.get("email")).trim(), display_name: String(f.get("name")).trim(), password: String(f.get("password")), roles: picked.length ? picked : undefined },
        newIdempotencyKey(),
      ),
    );
    if (ok) {
      setPicked([]);
      onDone();
      onClose();
    }
  }
  return (
    <Modal open={open} title="Create user" onClose={() => { act.clear(); onClose(); }}>
      <form onSubmit={submit} className="space-y-4">
        <ErrorNote message={act.error} />
        <Field label="Email">{(id) => <input id={id} name="email" type="email" required autoComplete="off" className={inputCls} />}</Field>
        <Field label="Display name">{(id) => <input id={id} name="name" required maxLength={120} className={inputCls} />}</Field>
        <Field label="Initial password" hint="Share it through a secure channel; the user should change it after first sign-in.">
          {(id) => <input id={id} name="password" type="password" required minLength={8} maxLength={256} autoComplete="new-password" className={inputCls} />}
        </Field>
        <RolePicker roles={roles.data?.map((r) => r.name)} error={roles.error} value={picked} onChange={setPicked} />
        <div className="flex justify-end gap-2">
          <button type="button" className={btn} onClick={onClose}>Cancel</button>
          <button type="submit" className={btnPrimary} disabled={act.busy}>{act.busy ? "Creating…" : "Create user"}</button>
        </div>
      </form>
    </Modal>
  );
}

function RolePicker({ roles, error, value, onChange }: { roles: string[] | undefined; error: string | null; value: string[]; onChange: (v: string[]) => void }) {
  return (
    <fieldset>
      <legend className="mb-1 text-sm font-medium">Roles</legend>
      {error ? <ErrorNote message={error} /> : null}
      {!roles && !error ? <Loading label="Loading roles" /> : null}
      <div className="flex flex-wrap gap-x-4 gap-y-2">
        {roles?.map((r) => (
          <label key={r} className="flex items-center gap-2 text-sm">
            <input type="checkbox" checked={value.includes(r)} onChange={(e) => onChange(e.target.checked ? [...value, r] : value.filter((x) => x !== r))} className="size-6 accent-[var(--color-accent)]" />
            {r}
          </label>
        ))}
      </div>
    </fieldset>
  );
}

function ManageUser({ user, onClose, onChanged, canManage }: { user: UserOut | null; onClose: () => void; onChanged: () => void; canManage: boolean }) {
  return (
    <Modal open={user !== null} title={user ? `Manage ${user.display_name}` : "Manage user"} onClose={onClose}>
      {user ? <ManageBody key={user.id} user={user} onChanged={onChanged} onClose={onClose} canManage={canManage} /> : null}
    </Modal>
  );
}

function ManageBody({ user, onChanged, onClose, canManage }: { user: UserOut; onChanged: () => void; onClose: () => void; canManage: boolean }) {
  const canRbac = useCan("rbac:manage");
  const me = useSession();
  const roles = useQuery((s) => api.rbac.roles(s));
  const sessions = useQuery((s) => extra.sessions(user.id, s), [user.id], canManage);
  const [picked, setPicked] = useState<string[]>(user.roles);
  const [name, setName] = useState(user.display_name);
  const [active, setActive] = useState(user.is_active);
  const act = useAction();
  const [msg, setMsg] = useState<string | null>(null);
  const self = user.id === me.user.id;

  async function saveProfile() {
    const ok = await act.run(() => api.users.update(user.id, { display_name: name.trim(), is_active: active }));
    if (ok) { setMsg("Profile saved."); onChanged(); }
  }
  async function saveRoles() {
    const ok = await act.run(() => api.rbac.setUserRoles(user.id, { roles: picked }));
    if (ok) { setMsg("Roles saved."); onChanged(); }
  }
  async function revoke() {
    const ok = await act.run(() => extra.revokeAll(user.id));
    if (ok) { setMsg("All sessions revoked."); sessions.reload(); }
  }
  return (
    <div className="space-y-5">
      <p className="break-all text-sm text-muted">{user.email}</p>
      <ErrorNote message={act.error} />
      {msg ? <p role="status" className="text-sm text-ok">{msg}</p> : null}
      <fieldset disabled={!canManage || act.busy} className="space-y-3">
        <Field label="Display name">{(id) => <input id={id} value={name} onChange={(e) => setName(e.target.value)} maxLength={120} className={inputCls} />}</Field>
        <label className="flex items-center gap-2 text-sm">
          <input type="checkbox" checked={active} onChange={(e) => setActive(e.target.checked)} disabled={self} className="size-6 accent-[var(--color-accent)]" />
          Account active{self ? " (you cannot deactivate yourself)" : ""}
        </label>
        <button type="button" className={btnPrimary} onClick={saveProfile} disabled={!name.trim()}>Save profile</button>
      </fieldset>
      <fieldset disabled={!canRbac || act.busy} className="space-y-3 border-t border-line pt-4">
        <RolePicker roles={roles.data?.map((r) => r.name)} error={roles.error} value={picked} onChange={setPicked} />
        {!canRbac ? <p className="text-xs text-muted">Changing roles requires rbac:manage.</p> : <p className="text-xs text-muted">The last owner cannot be removed; the server enforces this.</p>}
        <button type="button" className={btnPrimary} onClick={saveRoles}>Save roles</button>
      </fieldset>
      {canManage ? (
        <div className="space-y-2 border-t border-line pt-4">
          <h3 className="text-sm font-medium">Sessions</h3>
          <ErrorNote message={sessions.error} onRetry={sessions.reload} />
          {sessions.loading ? <Loading label="Loading sessions" /> : null}
          {sessions.data && sessions.data.length === 0 ? <p className="text-sm text-muted">No sessions.</p> : null}
          <ul className="space-y-1 text-xs text-muted">
            {sessions.data?.map((s) => (
              <li key={s.id}>
                {fmtDate(s.created_at)} · {s.ip ?? "unknown IP"} · {s.revoked ? "revoked" : `expires ${fmtDate(s.expires_at)}`}{s.current ? " · this session" : ""}
              </li>
            ))}
          </ul>
          <button type="button" className={btnDanger} onClick={revoke} disabled={act.busy}>Revoke all sessions</button>
        </div>
      ) : null}
      <div className="flex justify-end"><button type="button" className={btn} onClick={onClose}>Close</button></div>
    </div>
  );
}

function Lockouts() {
  const lo = useQuery((s) => extra.lockouts(s));
  const act = useAction();
  return (
    <Card title="Sign-in lockouts" actions={<button type="button" className={btn} onClick={lo.reload}>Refresh</button>}>
      <p className="mb-3 text-sm text-muted">Accounts and addresses currently throttled after repeated failed sign-ins. Clearing a lockout is recorded in the audit log.</p>
      <ErrorNote message={lo.error ?? act.error} onRetry={lo.error ? lo.reload : undefined} />
      {lo.loading && !lo.data ? <Loading label="Loading lockouts" /> : null}
      {lo.data && lo.data.length === 0 ? <Empty title="No active lockouts" /> : null}
      {lo.data && lo.data.length > 0 ? (
        <ul className="divide-y divide-line">
          {lo.data.map((l) => (
            <li key={l.id} className="flex flex-wrap items-center justify-between gap-2 py-2 text-sm">
              <span>
                {l.email ?? "unknown account"} · {l.ip ?? "unknown IP"} · {l.failures} failures
                <span className="block text-xs text-muted">{l.locked_until ? `locked until ${fmtDate(l.locked_until)}` : "not currently locked"}</span>
              </span>
              <button type="button" className={btn} disabled={act.busy} onClick={async () => { if (await act.run(() => extra.clearLockout(l.id))) lo.reload(); }}>Clear</button>
            </li>
          ))}
        </ul>
      ) : null}
    </Card>
  );
}
