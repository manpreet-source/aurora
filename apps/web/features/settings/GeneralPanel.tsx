"use client";
import { useEffect, useState } from "react";
import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { Card, CardHeader } from "@/components/ui/Card";
import { Field, Input } from "@/components/ui/Input";
import { useToast } from "@/components/ui/Toast";
import { api } from "@/lib/api/endpoints";
import { useApiQuery } from "@/lib/api/hooks/use-polling";
import type { SettingsUpdate, TenantSettings } from "@/lib/api/types";
import { Async, errMessage, READ_ONLY_NOTE, Toggle } from "./shared";

interface Draft {
  model: string;
  temperature: string;
  maxTokens: string;
  retention: string;
  approval: boolean;
  cloud: boolean;
}
const toDraft = (s: TenantSettings): Draft => ({
  model: s.default_model_id ?? "",
  temperature: String(s.chat_temperature),
  maxTokens: String(s.chat_max_tokens),
  retention: s.memory_default_retention_days == null ? "" : String(s.memory_default_retention_days),
  approval: s.require_approval_for_high_risk,
  cloud: s.allow_cloud_compute,
});

function validate(d: Draft): Record<string, string> {
  const e: Record<string, string> = {};
  const t = Number(d.temperature);
  if (d.temperature.trim() === "" || !Number.isFinite(t) || t < 0 || t > 2) e.temperature = "A number between 0 and 2.";
  const m = Number(d.maxTokens);
  if (!Number.isInteger(m) || m < 1) e.maxTokens = "A whole number of at least 1.";
  if (d.retention.trim() !== "") {
    const r = Number(d.retention);
    if (!Number.isInteger(r) || r < 1) e.retention = "A whole number of days, or leave empty to keep forever.";
  }
  return e;
}

function Form({ initial, canManage, onSaved }: { initial: TenantSettings; canManage: boolean; onSaved: () => void }) {
  const { toast } = useToast();
  const models = useApiQuery((s) => api.models.list({ enabled: true }, s), []);
  const [d, setD] = useState<Draft>(toDraft(initial));
  const [saving, setSaving] = useState(false);
  const [serverErr, setServerErr] = useState<string | null>(null);
  useEffect(() => setD(toDraft(initial)), [initial]);
  const errors = validate(d);
  const dirty = JSON.stringify(d) !== JSON.stringify(toDraft(initial));
  const set = <K extends keyof Draft>(k: K, v: Draft[K]) => setD((p) => ({ ...p, [k]: v }));
  const modelKnown = !d.model || models.data?.some((m) => m.id === d.model);

  async function save() {
    if (Object.keys(errors).length) return;
    const body: SettingsUpdate = {
      default_model_id: d.model || null,
      chat_temperature: Number(d.temperature),
      chat_max_tokens: Number(d.maxTokens),
      memory_default_retention_days: d.retention.trim() === "" ? null : Number(d.retention),
      require_approval_for_high_risk: d.approval,
      allow_cloud_compute: d.cloud,
    };
    setSaving(true);
    setServerErr(null);
    try {
      await api.system.updateSettings(body);
      toast("Settings saved", "ok");
      onSaved();
    } catch (e) {
      setServerErr(errMessage(e));
      toast(`Save failed: ${errMessage(e)}`, "error");
    } finally {
      setSaving(false);
    }
  }

  const dis = !canManage || saving;
  return (
    <form
      onSubmit={(e) => {
        e.preventDefault();
        void save();
      }}
      className="space-y-6"
    >
      {!canManage && <p className="text-sm text-muted">{READ_ONLY_NOTE}</p>}
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label="Default model" hint={models.error ? "Model list unavailable." : "Used when a chat does not choose one. Empty = routing policy decides."}>
          {(p) => (
            <select {...p} value={d.model} disabled={dis} onChange={(e) => set("model", e.target.value)} className="h-10 w-full rounded-lg border border-line-strong bg-bg-2 px-3 text-sm text-text disabled:opacity-50">
              <option value="">Automatic (routing policy)</option>
              {!modelKnown && <option value={d.model}>Unknown model ({d.model.slice(0, 8)})</option>}
              {models.data?.map((m) => (
                <option key={m.id} value={m.id}>{m.display_name} · {m.provider_name}{m.simulated ? " (simulated)" : ""}</option>
              ))}
            </select>
          )}
        </Field>
        <Field label="Interface theme" hint="Aurora is dark-only.">
          {(p) => <Input {...p} value="Dark" disabled readOnly />}
        </Field>
        <Field label="Chat temperature" error={errors.temperature} hint="0 = most deterministic, 2 = most varied.">
          {(p) => <Input {...p} inputMode="decimal" value={d.temperature} disabled={dis} onChange={(e) => set("temperature", e.target.value)} />}
        </Field>
        <Field label="Chat max tokens" error={errors.maxTokens} hint="Upper bound on a single reply.">
          {(p) => <Input {...p} inputMode="numeric" value={d.maxTokens} disabled={dis} onChange={(e) => set("maxTokens", e.target.value)} />}
        </Field>
        <Field label="Memory retention (days)" error={errors.retention} hint="Default TTL for new memory records. Empty = no expiry.">
          {(p) => <Input {...p} inputMode="numeric" placeholder="No expiry" value={d.retention} disabled={dis} onChange={(e) => set("retention", e.target.value)} />}
        </Field>
        <Field label="Audit retention (days)" hint="Read-only. The audit chain is append-only.">
          {(p) => <Input {...p} value={String(initial.audit_retention_days)} disabled readOnly />}
        </Field>
      </div>
      <div className="divide-y divide-line rounded-lg border border-line px-4">
        <Toggle label="Require approval for high-risk actions" hint="High and critical risk actions wait in the approvals queue." checked={d.approval} disabled={dis} onChange={(v) => set("approval", v)} />
        <Toggle label="Allow cloud compute" hint="Phase 1 has no cloud executor, so this only records intent; confidential data never leaves local." checked={d.cloud} disabled={dis} onChange={(v) => set("cloud", v)} />
      </div>
      {serverErr && <p role="alert" className="text-sm text-danger">{serverErr}</p>}
      {canManage && (
        <div className="flex gap-2">
          <Button type="submit" variant="primary" loading={saving} disabled={!dirty || Object.keys(errors).length > 0}>Save changes</Button>
          <Button disabled={!dirty || saving} onClick={() => setD(toDraft(initial))}>Discard</Button>
        </div>
      )}
    </form>
  );
}

export function GeneralPanel({ perms }: { perms: string[] }) {
  const q = useApiQuery((s) => api.system.settings(s), []);
  return (
    <Card>
      <CardHeader title="Workspace defaults" description="Tenant-wide settings. Recorded and audited, but not yet applied: chat, memory and security do not read these values yet. They never alter model weights." actions={<Badge>tenant</Badge>} />
      <Async q={q} label="Settings">
        {(s) => <Form initial={s} canManage={perms.includes("settings:manage") || perms.includes("*")} onSaved={() => void q.refetch()} />}
      </Async>
    </Card>
  );
}
