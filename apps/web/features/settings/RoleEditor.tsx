"use client";
import { useMemo, useState } from "react";
import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { Card, CardHeader } from "@/components/ui/Card";
import { Dialog } from "@/components/ui/Dialog";
import { Field, Input } from "@/components/ui/Input";
import { Table, TBody, Td, Th, THead, Tr } from "@/components/ui/Table";
import { useToast } from "@/components/ui/Toast";
import { api } from "@/lib/api/endpoints";
import { useApiQuery } from "@/lib/api/hooks/use-polling";
import type { PermissionOut, RoleOut } from "@/lib/api/types";
import { Async, can, errMessage } from "./shared";

const NAME = /^[a-z][a-z0-9_-]{1,39}$/;

function RoleDialog({ open, role, perms, mine, onClose, onSaved }: {
  open: boolean; role: RoleOut | "new" | null; perms: PermissionOut[]; mine: string[]; onClose: () => void; onSaved: () => void;
}) {
  const { toast } = useToast();
  const editing = role && role !== "new" ? role : null;
  const [name, setName] = useState(editing?.name ?? "");
  const [desc, setDesc] = useState(editing?.description ?? "");
  const [sel, setSel] = useState<string[]>(editing?.permissions ?? []);
  const [filter, setFilter] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const groups = useMemo(() => {
    const m = new Map<string, PermissionOut[]>();
    for (const p of perms) {
      if (filter && !`${p.key} ${p.description}`.toLowerCase().includes(filter.toLowerCase())) continue;
      const g = p.key.split(":")[0] ?? "other";
      m.set(g, [...(m.get(g) ?? []), p]);
    }
    return [...m.entries()].sort(([a], [b]) => a.localeCompare(b));
  }, [perms, filter]);

  const nameOk = editing ? true : NAME.test(name);
  async function save() {
    setBusy(true); setErr(null);
    try {
      if (editing?.id) await api.rbac.updateRole(editing.id, { description: desc.trim(), permissions: sel });
      else await api.rbac.createRole({ name, description: desc.trim(), permissions: sel });
      toast(editing ? "Role updated." : "Role created.", "ok"); onClose(); onSaved();
    } catch (e) { setErr(errMessage(e)); } finally { setBusy(false); }
  }
  return (
    <Dialog open={open} onClose={onClose} title={editing ? `Edit role ${editing.name}` : "New custom role"}
      description="You can only grant permissions you hold yourself; the server rejects anything else."
      footer={<><Button variant="ghost" onClick={onClose}>Cancel</Button><Button variant="primary" loading={busy} disabled={!nameOk} onClick={() => void save()}>{editing ? "Save changes" : "Create role"}</Button></>}>
      <div className="space-y-3">
        {!editing && <Field label="Name" hint="Lowercase letters, digits, - and _." error={name && !nameOk ? "2 to 40 characters, starting with a letter." : null}>{(p) => <Input {...p} value={name} onChange={(e) => setName(e.target.value)} />}</Field>}
        <Field label="Description">{(p) => <Input {...p} maxLength={200} value={desc} onChange={(e) => setDesc(e.target.value)} />}</Field>
        <Field label="Filter permissions">{(p) => <Input {...p} type="search" value={filter} onChange={(e) => setFilter(e.target.value)} />}</Field>
        <div className="max-h-72 space-y-3 overflow-y-auto rounded-lg border border-line p-3">
          {groups.length === 0 && <p className="text-sm text-muted">No permissions match.</p>}
          {groups.map(([g, ps]) => (
            <fieldset key={g}>
              <legend className="text-xs font-semibold uppercase tracking-wide text-muted">{g}</legend>
              {ps.map((p) => {
                const lacks = !can(mine, p.key);
                return (
                  <label key={p.key} className="flex items-start gap-2 py-0.5 text-sm">
                    <input type="checkbox" className="mt-1 size-4 accent-accent" checked={sel.includes(p.key)} disabled={lacks && !sel.includes(p.key)}
                      onChange={(e) => setSel((x) => (e.target.checked ? [...x, p.key] : x.filter((y) => y !== p.key)))} />
                    <span><span className="font-mono text-xs">{p.key}</span><span className="block text-xs text-muted">{p.description}{lacks ? " (you do not hold this)" : ""}</span></span>
                  </label>
                );
              })}
            </fieldset>
          ))}
        </div>
        <p className="text-xs text-muted">{sel.length} permission{sel.length === 1 ? "" : "s"} selected.</p>
        {err && <p role="alert" className="text-sm text-danger">{err}</p>}
      </div>
    </Dialog>
  );
}

export function RoleEditor({ roles, myPerms, onChanged }: { roles: RoleOut[]; myPerms: string[]; onChanged: () => void }) {
  const canManage = can(myPerms, "rbac:manage");
  const cat = useApiQuery((s) => api.rbac.permissions(s), []);
  const { toast } = useToast();
  const [dlg, setDlg] = useState<RoleOut | "new" | null>(null);
  const [del, setDel] = useState<RoleOut | null>(null);
  const [busy, setBusy] = useState(false);

  async function remove() {
    if (!del?.id) return;
    setBusy(true);
    try { await api.rbac.deleteRole(del.id); toast("Role deleted.", "ok"); setDel(null); onChanged(); }
    catch (e) { toast(errMessage(e), "error"); setDel(null); } finally { setBusy(false); }
  }
  return (
    <Card>
      <CardHeader title="Roles" description="Built-in roles are fixed. Custom roles can be edited here; the server enforces every permission."
        actions={canManage && <Button size="sm" variant="primary" onClick={() => setDlg("new")}>New role</Button>} />
      <Table caption="Roles and permissions">
        <THead><Tr><Th>Role</Th><Th>Permissions</Th>{canManage && <Th><span className="sr-only">Actions</span></Th>}</Tr></THead>
        <TBody>
          {roles.map((r) => (
            <Tr key={r.name}>
              <Td className="whitespace-nowrap"><span className="font-medium">{r.name}</span> {r.builtin && <Badge>built-in</Badge>}<p className="text-xs text-muted">{r.description}</p></Td>
              <Td><p className="break-words font-mono text-xs text-muted">{r.permissions.join(", ") || "none"}</p></Td>
              {canManage && <Td>{!r.builtin && r.id && <div className="flex gap-2"><Button size="sm" onClick={() => setDlg(r)}>Edit</Button><Button size="sm" variant="danger" onClick={() => setDel(r)}>Delete</Button></div>}</Td>}
            </Tr>
          ))}
        </TBody>
      </Table>
      {canManage && (
        <Async q={cat} label="Permission catalogue">
          {(perms) => dlg !== null && <RoleDialog key={dlg === "new" ? "new" : dlg.name} open role={dlg} perms={perms} mine={myPerms} onClose={() => setDlg(null)} onSaved={onChanged} />}
        </Async>
      )}
      <Dialog open={del !== null} onClose={() => setDel(null)} title={`Delete role ${del?.name ?? ""}`} description="Fails if any user still holds this role."
        footer={<><Button variant="ghost" onClick={() => setDel(null)}>Cancel</Button><Button variant="danger" loading={busy} onClick={() => void remove()}>Delete role</Button></>} />
    </Card>
  );
}
