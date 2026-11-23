"use client";

import { useMemo, useState, type FormEvent } from "react";
import { api } from "@/lib/api";
import { useAction, useQuery } from "@/lib/hooks";
import { useCan } from "@/components/session";
import { Badge, btn, btnDanger, btnPrimary, Card, Denied, Empty, ErrorNote, Field, inputCls, Loading, Modal, PageHeader } from "@/components/ui";
import type { PermissionOut, RoleOut } from "@aurora/api";

export function RolesView() {
  const canRead = useCan("rbac:read");
  const canManage = useCan("rbac:manage");
  const roles = useQuery((s) => api.rbac.roles(s), [], canRead);
  const perms = useQuery((s) => api.rbac.permissions(s), [], canRead);
  const [editing, setEditing] = useState<RoleOut | "new" | null>(null);
  const [deleting, setDeleting] = useState<RoleOut | null>(null);

  if (!canRead) return <><PageHeader title="Roles and permissions" intro="What each role may do." /><Denied need="rbac:read" /></>;

  return (
    <>
      <PageHeader
        title="Roles and permissions"
        intro="Built-in roles are fixed. Custom roles can be created, edited and deleted while no user holds them. The server decides permissions; you cannot grant what you lack."
        actions={canManage ? <button type="button" className={btnPrimary} onClick={() => setEditing("new")}>Create role</button> : null}
      />
      <ErrorNote message={roles.error ?? perms.error} onRetry={() => { roles.reload(); perms.reload(); }} />
      {roles.loading && !roles.data ? <Loading label="Loading roles" /> : null}
      {roles.data && roles.data.length === 0 ? <Empty title="No roles defined" /> : null}
      <div className="grid gap-4 md:grid-cols-2">
        {roles.data?.map((r) => (
          <Card key={r.id ?? r.name} title={r.name} actions={<Badge tone={r.builtin ? "neutral" : "info"}>{r.builtin ? "Built-in" : "Custom"}</Badge>}>
            <p className="mb-3 text-sm text-muted">{r.description || "No description."}</p>
            <details className="text-sm">
              <summary className="cursor-pointer text-muted">{r.permissions.length} permission{r.permissions.length === 1 ? "" : "s"}</summary>
              <ul className="mt-2 flex flex-wrap gap-1">{r.permissions.map((p) => <li key={p}><code className="rounded bg-white/5 px-1.5 py-0.5 font-mono text-xs">{p}</code></li>)}</ul>
            </details>
            {canManage && !r.builtin ? (
              <div className="mt-3 flex gap-2">
                <button type="button" className={btn} onClick={() => setEditing(r)} aria-label={`Edit role ${r.name}`}>Edit</button>
                <button type="button" className={btnDanger} onClick={() => setDeleting(r)} aria-label={`Delete role ${r.name}`}>Delete</button>
              </div>
            ) : null}
          </Card>
        ))}
      </div>
      <Card title="Permission catalogue">
        {perms.loading && !perms.data ? <Loading label="Loading permissions" /> : null}
        {perms.data ? (
          <dl className="grid gap-x-6 gap-y-2 text-sm sm:grid-cols-2">
            {perms.data.map((p) => (
              <div key={p.key}><dt><code className="font-mono text-xs text-accent">{p.key}</code></dt><dd className="text-muted">{p.description}</dd></div>
            ))}
          </dl>
        ) : null}
      </Card>
      <RoleEditor role={editing} permissions={perms.data ?? []} onClose={() => setEditing(null)} onDone={roles.reload} />
      <DeleteRole role={deleting} onClose={() => setDeleting(null)} onDone={roles.reload} />
    </>
  );
}

function RoleEditor({ role, permissions, onClose, onDone }: { role: RoleOut | "new" | null; permissions: PermissionOut[]; onClose: () => void; onDone: () => void }) {
  return (
    <Modal open={role !== null} title={role === "new" ? "Create role" : "Edit role"} onClose={onClose}>
      {role !== null ? <EditorBody key={role === "new" ? "new" : role.id} role={role} permissions={permissions} onClose={onClose} onDone={onDone} /> : null}
    </Modal>
  );
}

function EditorBody({ role, permissions, onClose, onDone }: { role: RoleOut | "new"; permissions: PermissionOut[]; onClose: () => void; onDone: () => void }) {
  const existing = role === "new" ? null : role;
  const act = useAction();
  const [name, setName] = useState(existing?.name ?? "");
  const [desc, setDesc] = useState(existing?.description ?? "");
  const [sel, setSel] = useState<Set<string>>(new Set(existing?.permissions ?? []));
  const groups = useMemo(() => {
    const g = new Map<string, PermissionOut[]>();
    for (const p of permissions) g.set(p.key.split(":")[0], [...(g.get(p.key.split(":")[0]) ?? []), p]);
    return [...g.entries()];
  }, [permissions]);
  const toggle = (k: string, on: boolean) => setSel((s) => { const n = new Set(s); if (on) n.add(k); else n.delete(k); return n; });

  async function submit(e: FormEvent) {
    e.preventDefault();
    const list = [...sel].sort();
    const ok = await act.run(() => (existing?.id ? api.rbac.updateRole(existing.id, { description: desc, permissions: list }) : api.rbac.createRole({ name: name.trim(), description: desc, permissions: list })));
    if (ok) { onDone(); onClose(); }
  }
  return (
    <form onSubmit={submit} className="space-y-4">
      <ErrorNote message={act.error} />
      <Field label="Name" hint={existing ? "Role names cannot be changed." : "Lowercase letters, digits, dashes."}>
        {(id) => <input id={id} value={name} onChange={(e) => setName(e.target.value)} required disabled={!!existing} maxLength={64} className={inputCls} />}
      </Field>
      <Field label="Description">{(id) => <input id={id} value={desc} onChange={(e) => setDesc(e.target.value)} maxLength={300} className={inputCls} />}</Field>
      <div className="max-h-64 space-y-3 overflow-y-auto pr-1">
        {groups.map(([g, ps]) => (
          <fieldset key={g}>
            <legend className="text-xs font-semibold uppercase tracking-wide text-muted">{g}</legend>
            <div className="mt-1 grid gap-1 sm:grid-cols-2">
              {ps.map((p) => (
                <label key={p.key} className="flex items-start gap-2 text-sm" title={p.description}>
                  <input type="checkbox" checked={sel.has(p.key)} onChange={(e) => toggle(p.key, e.target.checked)} className="mt-0.5 size-6 accent-[var(--color-accent)]" />
                  <span className="font-mono text-xs">{p.key}</span>
                </label>
              ))}
            </div>
          </fieldset>
        ))}
        {groups.length === 0 ? <p className="text-sm text-muted">Permission catalogue unavailable.</p> : null}
      </div>
      <div className="flex justify-end gap-2">
        <button type="button" className={btn} onClick={onClose}>Cancel</button>
        <button type="submit" className={btnPrimary} disabled={act.busy || !name.trim()}>{act.busy ? "Saving…" : "Save role"}</button>
      </div>
    </form>
  );
}

function DeleteRole({ role, onClose, onDone }: { role: RoleOut | null; onClose: () => void; onDone: () => void }) {
  const act = useAction();
  return (
    <Modal open={role !== null} title="Delete role" onClose={() => { act.clear(); onClose(); }}>
      {role ? (
        <div className="space-y-4">
          <ErrorNote message={act.error} />
          <p className="text-sm">Delete the custom role <strong>{role.name}</strong>? This cannot be undone, and fails if any user still holds it.</p>
          <div className="flex justify-end gap-2">
            <button type="button" className={btn} onClick={onClose}>Cancel</button>
            <button type="button" className={btnDanger} disabled={act.busy || !role.id} onClick={async () => { if (role.id && (await act.run(() => api.rbac.deleteRole(role.id as string)))) { onDone(); onClose(); } }}>
              {act.busy ? "Deleting…" : "Delete role"}
            </button>
          </div>
        </div>
      ) : null}
    </Modal>
  );
}
