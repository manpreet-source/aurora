"use client";
import { useState } from "react";
import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { Card } from "@/components/ui/Card";
import { Dialog } from "@/components/ui/Dialog";
import { EmptyState } from "@/components/ui/EmptyState";
import { Field, Input } from "@/components/ui/Input";
import { LoadingState } from "@/components/ui/Skeleton";
import { useToast } from "@/components/ui/Toast";
import { formatDateTime, formatDuration } from "@/lib/format";
import type { ProviderKind, ProviderOut, ProviderTestOut } from "@/lib/api/types";
import { errInfo, modelsApi, type Resource } from "./api";
import { ErrBox, SelectField, SimulatedBadge, StatusBadge } from "./shared";

const KINDS: Array<{ id: ProviderKind; label: string; hint: string }> = [
  { id: "openai_compatible", label: "OpenAI-compatible endpoint", hint: "vLLM, Ollama (/v1), LM Studio, or any compatible API. Base URL required." },
  { id: "anthropic", label: "Anthropic Messages API", hint: "External provider. Requires an API key." },
];

function ProviderDialog({ open, provider, onClose, onSaved }: { open: boolean; provider: ProviderOut | null; onClose: () => void; onSaved: () => void }) {
  const { toast } = useToast();
  const [name, setName] = useState(provider?.name ?? "");
  const [kind, setKind] = useState<ProviderKind>(provider?.kind ?? "openai_compatible");
  const [baseUrl, setBaseUrl] = useState(provider?.base_url ?? "");
  const [apiKey, setApiKey] = useState("");
  const [defaultModel, setDefaultModel] = useState(provider?.default_model ?? "");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const editing = provider !== null;
  const fixedKind = editing && provider.kind === "local_fallback";

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    if (!name.trim()) return setErr("Name is required.");
    if (!fixedKind && kind === "openai_compatible" && !baseUrl.trim()) return setErr("Base URL is required.");
    setBusy(true);
    setErr(null);
    try {
      if (editing) {
        await modelsApi.updateProvider(provider.id, {
          name: name.trim(),
          ...(fixedKind ? {} : { base_url: baseUrl.trim() || null }),
          ...(apiKey ? { api_key: apiKey } : {}),
          default_model: defaultModel.trim() || null,
        });
      } else {
        await modelsApi.createProvider({
          name: name.trim(), kind, base_url: baseUrl.trim() || null,
          ...(apiKey ? { api_key: apiKey } : {}), default_model: defaultModel.trim() || null,
        });
      }
      toast(editing ? "Provider updated." : "Provider created. Run a connectivity test, then discover models.", "ok");
      setApiKey("");
      onSaved();
      onClose();
    } catch (x) {
      const i = errInfo(x);
      setErr(i.requestId ? `${i.message} (request id ${i.requestId})` : i.message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <Dialog open={open} onClose={onClose} title={editing ? `Edit ${provider.name}` : "Add provider"} description="Providers are replaceable adapters. Self-hosted endpoints work without any external account.">
      <form onSubmit={submit} className="space-y-4">
        <Field label="Name">{(p) => <Input {...p} value={name} onChange={(e) => setName(e.target.value)} maxLength={80} required />}</Field>
        {!editing && (
          <Field label="Type" hint={KINDS.find((k) => k.id === kind)?.hint}>
            {(p) => (
              <SelectField {...p} value={kind} onChange={(e) => setKind(e.target.value as ProviderKind)}>
                {KINDS.map((k) => <option key={k.id} value={k.id}>{k.label}</option>)}
              </SelectField>
            )}
          </Field>
        )}
        {!fixedKind && (
          <>
            <Field label="Base URL" hint={kind === "anthropic" ? "Optional; leave empty for the provider default." : "Example: http://127.0.0.1:11434/v1"}>
              {(p) => <Input {...p} type="url" value={baseUrl} onChange={(e) => setBaseUrl(e.target.value)} placeholder="http://host:port/v1" />}
            </Field>
            <Field label="API key" hint={editing ? (provider.has_api_key ? "A key is stored and never shown. Enter a value only to replace it." : "No key stored.") : "Write-only. Stored encrypted server-side; optional for local endpoints."}>
              {(p) => <Input {...p} type="password" autoComplete="off" value={apiKey} onChange={(e) => setApiKey(e.target.value)} />}
            </Field>
          </>
        )}
        <Field label="Default model name" hint="Optional. Use a name discovered from this provider.">
          {(p) => <Input {...p} value={defaultModel} onChange={(e) => setDefaultModel(e.target.value)} />}
        </Field>
        {err && <p role="alert" className="text-sm text-danger">{err}</p>}
        <div className="flex justify-end gap-2 pt-2">
          <Button onClick={onClose}>Cancel</Button>
          <Button type="submit" variant="primary" loading={busy}>{editing ? "Save" : "Create provider"}</Button>
        </div>
      </form>
    </Dialog>
  );
}

function ProviderCard({ p, canManage, onChanged }: { p: ProviderOut; canManage: boolean; onChanged: () => void }) {
  const { toast } = useToast();
  const [busy, setBusy] = useState<string | null>(null);
  const [test, setTest] = useState<ProviderTestOut | null>(null);
  const [editing, setEditing] = useState(false);
  const [confirmDel, setConfirmDel] = useState(false);

  async function run(key: string, fn: () => Promise<void>) {
    setBusy(key);
    try { await fn(); } catch (x) {
      const i = errInfo(x);
      toast(`${i.message}${i.requestId ? ` (request id ${i.requestId})` : ""}`, "error");
    } finally { setBusy(null); }
  }

  return (
    <Card className="flex flex-col gap-3">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="min-w-0">
          <h2 className="truncate text-sm font-semibold">{p.name}</h2>
          <p className="mt-0.5 break-all font-mono text-xs text-muted">{p.base_url ?? (p.kind === "local_fallback" ? "built-in, offline" : "provider default endpoint")}</p>
        </div>
        <div className="flex flex-wrap gap-1.5">
          <StatusBadge status={p.status} />
          {p.simulated && <SimulatedBadge />}
          {!p.enabled && <Badge>disabled</Badge>}
        </div>
      </div>
      {p.simulated && <p className="text-xs text-warm">Deterministic local fallback: rule-based output, not a language model.</p>}
      <p className="text-xs text-muted">{p.status_detail || "No status detail reported."}</p>
      <dl className="grid grid-cols-2 gap-x-4 gap-y-1 text-xs">
        <dt className="text-muted">Type</dt><dd>{p.kind}</dd>
        <dt className="text-muted">API key</dt><dd>{p.kind === "local_fallback" ? "not used" : p.has_api_key ? "stored (hidden)" : "none"}</dd>
        <dt className="text-muted">Default model</dt><dd className="truncate">{p.default_model ?? "none"}</dd>
        <dt className="text-muted">Last checked</dt><dd>{p.last_checked_at ? formatDateTime(p.last_checked_at) : "never"}</dd>
      </dl>
      {test && (
        <p role="status" className={`rounded-md border px-3 py-2 text-xs ${test.ok ? "border-ok/40 text-ok" : "border-danger/40 text-danger"}`}>
          {test.ok ? "Reachable" : "Failed"}: {test.detail}
          {test.latency_ms != null && ` · ${formatDuration(test.latency_ms)}`}
          {test.models_found != null && ` · ${test.models_found} models found`}
        </p>
      )}
      {canManage && (
        <div className="mt-auto flex flex-wrap gap-2 pt-1">
          <Button size="sm" loading={busy === "test"} onClick={() => run("test", async () => { setTest(await modelsApi.testProvider(p.id)); onChanged(); })}>Test connection</Button>
          <Button size="sm" loading={busy === "toggle"} onClick={() => run("toggle", async () => { await modelsApi.updateProvider(p.id, { enabled: !p.enabled }); toast(p.enabled ? "Provider disabled." : "Provider enabled.", "ok"); onChanged(); })}>
            {p.enabled ? "Disable" : "Enable"}
          </Button>
          <Button size="sm" variant="ghost" onClick={() => setEditing(true)}>Edit</Button>
          {p.kind !== "local_fallback" && <Button size="sm" variant="danger" onClick={() => setConfirmDel(true)}>Delete</Button>}
        </div>
      )}
      {editing && <ProviderDialog open provider={p} onClose={() => setEditing(false)} onSaved={onChanged} />}
      <Dialog
        open={confirmDel}
        onClose={() => setConfirmDel(false)}
        title={`Delete ${p.name}?`}
        description="Its registered models are removed with it. Existing conversations keep their history."
        footer={
          <>
            <Button onClick={() => setConfirmDel(false)}>Cancel</Button>
            <Button variant="danger" loading={busy === "del"} onClick={() => run("del", async () => { await modelsApi.deleteProvider(p.id); toast("Provider deleted.", "ok"); setConfirmDel(false); onChanged(); })}>Delete provider</Button>
          </>
        }
      />
    </Card>
  );
}

export function ProvidersPanel({ res, canManage, onChanged }: { res: Resource<ProviderOut[]>; canManage: boolean; onChanged: () => void }) {
  const [adding, setAdding] = useState(false);
  if (res.loading && !res.data) return <LoadingState label="Loading providers" lines={4} />;
  if (res.error && !res.data) return <ErrBox error={res.error} onRetry={res.reload} />;
  const items = res.data ?? [];
  return (
    <div className="space-y-4">
      {res.error && <ErrBox error={res.error} title="Refresh failed" onRetry={res.reload} />}
      <div className="flex items-center justify-between gap-3">
        <p className="text-sm text-muted">{items.length} provider{items.length === 1 ? "" : "s"} configured.</p>
        {canManage && <Button variant="primary" size="sm" onClick={() => setAdding(true)}>Add provider</Button>}
      </div>
      {items.length === 0 ? (
        <EmptyState title="No providers" description="The local fallback is normally seeded automatically. Add a self-hosted or external provider to get real model output." />
      ) : (
        <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
          {items.map((p) => <ProviderCard key={p.id} p={p} canManage={canManage} onChanged={onChanged} />)}
        </div>
      )}
      {adding && <ProviderDialog open provider={null} onClose={() => setAdding(false)} onSaved={onChanged} />}
    </div>
  );
}
