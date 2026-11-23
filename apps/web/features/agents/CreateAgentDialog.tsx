"use client";
import { useState } from "react";
import { Button } from "@/components/ui/Button";
import { Dialog } from "@/components/ui/Dialog";
import { Field, Input, Textarea } from "@/components/ui/Input";
import { LoadingState } from "@/components/ui/Skeleton";
import { Tabs } from "@/components/ui/Tabs";
import { useToast } from "@/components/ui/Toast";
import { usePolling } from "@/lib/api/hooks/use-polling";
import { agentsApi, toErr } from "./api";
import { DEFAULT_CONFIG, DEFAULT_RULES, SCOPES, toggle, validateDraft } from "./logic";
import { CheckList, ErrBox, Select } from "./shared";
import type { AgentOut, ValidateOut } from "./types";

export function CreateAgentDialog({ open, onClose, onCreated }: { open: boolean; onClose: () => void; onCreated: (a: AgentOut) => void }) {
  const [mode, setMode] = useState("template");
  return (
    <Dialog open={open} onClose={onClose} title="New agent" description="New agents start as drafts. Nothing is enabled until you enable it.">
      <Tabs label="Creation method" value={mode} onChange={setMode} items={[
        { id: "template", label: "From template", content: <FromTemplate onCreated={onCreated} onClose={onClose} /> },
        { id: "custom", label: "Custom", content: <Custom onCreated={onCreated} onClose={onClose} /> },
      ]} />
    </Dialog>
  );
}

function FromTemplate({ onCreated, onClose }: { onCreated: (a: AgentOut) => void; onClose: () => void }) {
  const { toast } = useToast();
  const tpl = usePolling((s) => agentsApi.templates(s), { deps: ["tpl"] });
  const [tkey, setTkey] = useState("");
  const [key, setKey] = useState("");
  const [name, setName] = useState("");
  const [busy, setBusy] = useState(false);
  const chosen = tpl.data?.find((t) => t.key === (tkey || tpl.data?.[0]?.key));
  const keyErr = key && !/^[a-z][a-z0-9_]{1,47}$/.test(key) ? "2-48 characters: lowercase letters, digits, underscore; start with a letter." : null;

  async function submit() {
    if (!chosen) return;
    setBusy(true);
    try {
      onCreated(await agentsApi.instantiate(chosen.key, { key, name: name || undefined }));
      toast("Agent created as a draft.", "ok");
    } catch (e) { toast(toErr(e).message, "error"); } finally { setBusy(false); }
  }
  if (tpl.loading) return <LoadingState label="Loading templates" />;
  if (tpl.error) return <ErrBox error={tpl.error} onRetry={tpl.refetch} />;
  if (!tpl.data?.length) return <p className="text-sm text-muted">The backend lists no templates.</p>;
  return (
    <div className="space-y-3">
      <Select label="Template" value={chosen?.key ?? ""} onChange={setTkey} options={tpl.data.map((t) => [t.key, t.name] as const)} />
      {chosen && <div className="rounded-lg border border-line p-3 text-xs text-muted"><p>{chosen.description}</p><p className="mt-1">Scopes: <span className="font-mono">{chosen.scopes.join(", ") || "none"}</span></p></div>}
      <Field label="Agent key" hint="Unique per tenant; cannot be reused after retiring." error={keyErr}>{(p) => <Input {...p} value={key} onChange={(e) => setKey(e.target.value)} autoComplete="off" />}</Field>
      <Field label="Display name (optional)">{(p) => <Input {...p} value={name} onChange={(e) => setName(e.target.value)} maxLength={100} />}</Field>
      <div className="flex justify-end gap-2 pt-2"><Button onClick={onClose}>Cancel</Button><Button variant="primary" loading={busy} disabled={!key || !!keyErr} onClick={submit}>Create from template</Button></div>
    </div>
  );
}

function Custom({ onCreated, onClose }: { onCreated: (a: AgentOut) => void; onClose: () => void }) {
  const { toast } = useToast();
  const [key, setKey] = useState("");
  const [name, setName] = useState("");
  const [role, setRole] = useState("");
  const [description, setDescription] = useState("");
  const [scopes, setScopes] = useState<string[]>([]);
  const [busy, setBusy] = useState(false);
  const [check, setCheck] = useState<ValidateOut | null>(null);
  const draft = () => ({ key, name, role, description, scopes, tool_allowlist: [], config: DEFAULT_CONFIG, collaboration: DEFAULT_RULES, risk_ceiling: "medium" as const });
  const errs = validateDraft(draft());

  async function validate() {
    setBusy(true);
    try { setCheck(await agentsApi.validate(draft())); } catch (e) { toast(toErr(e).message, "error"); } finally { setBusy(false); }
  }
  async function submit() {
    setBusy(true);
    try { onCreated(await agentsApi.create(draft())); toast("Agent created as a draft.", "ok"); } catch (e) { toast(toErr(e).message, "error"); } finally { setBusy(false); }
  }
  return (
    <div className="space-y-3">
      <Field label="Agent key" error={key ? errs.key : undefined} hint="Lowercase, digits, underscore.">{(p) => <Input {...p} value={key} onChange={(e) => { setKey(e.target.value); setCheck(null); }} autoComplete="off" />}</Field>
      <Field label="Name" error={name ? errs.name : undefined}>{(p) => <Input {...p} value={name} maxLength={100} onChange={(e) => setName(e.target.value)} />}</Field>
      <Field label="Role">{(p) => <Input {...p} value={role} maxLength={200} onChange={(e) => setRole(e.target.value)} />}</Field>
      <Field label="Description">{(p) => <Textarea {...p} value={description} maxLength={1000} onChange={(e) => setDescription(e.target.value)} />}</Field>
      <CheckList legend="Scopes (explicit, never inherited)" items={SCOPES} selected={scopes} onToggle={(v) => { setScopes((s) => toggle(s, v)); setCheck(null); }} />
      {check && (
        <div role="status" className="rounded-lg border border-line p-3 text-sm">
          <p className={check.valid ? "text-ok" : "text-danger"}>{check.valid ? "Definition is valid." : "Definition is invalid."}</p>
          {[...check.errors.map((m) => ["Error", m]), ...check.warnings.map((m) => ["Warning", m])].map(([k, m], i) => <p key={i} className="text-xs text-muted">{k}: {m}</p>)}
        </div>
      )}
      <div className="flex flex-wrap justify-end gap-2 pt-2">
        <Button onClick={onClose}>Cancel</Button>
        <Button onClick={validate} loading={busy} disabled={!!errs.key || !!errs.name}>Validate</Button>
        <Button variant="primary" loading={busy} disabled={!!errs.key || !!errs.name} onClick={submit}>Create</Button>
      </div>
    </div>
  );
}
