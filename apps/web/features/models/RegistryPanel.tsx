"use client";
import { useMemo, useState } from "react";
import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { Dialog } from "@/components/ui/Dialog";
import { EmptyState } from "@/components/ui/EmptyState";
import { Field, Input } from "@/components/ui/Input";
import { LoadingState } from "@/components/ui/Skeleton";
import { Table, TBody, Td, Th, THead, Tr } from "@/components/ui/Table";
import { useToast } from "@/components/ui/Toast";
import type { ModelOut, ProviderOut } from "@/lib/api/types";
import { errInfo, modelsApi, type Resource } from "./api";
import { ctxLabel, ErrBox, SelectField, SimulatedBadge, StatusBadge } from "./shared";

function AddModelDialog({ providers, onClose, onSaved }: { providers: ProviderOut[]; onClose: () => void; onSaved: () => void }) {
  const { toast } = useToast();
  const [providerId, setProviderId] = useState(providers[0]?.id ?? "");
  const [name, setName] = useState("");
  const [caps, setCaps] = useState("chat");
  const [ctx, setCtx] = useState("");
  const [inCost, setInCost] = useState("0");
  const [outCost, setOutCost] = useState("0");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    const c = ctx.trim() ? Number(ctx) : null;
    const i = Number(inCost), o = Number(outCost);
    if (!providerId || !name.trim()) return setErr("Provider and model name are required.");
    if ((c !== null && (!Number.isInteger(c) || c <= 0)) || !(i >= 0) || !(o >= 0)) return setErr("Context window must be a positive integer; costs must be zero or more.");
    setBusy(true);
    setErr(null);
    try {
      await modelsApi.createModel({
        provider_id: providerId, name: name.trim(),
        capabilities: caps.split(",").map((s) => s.trim()).filter(Boolean),
        context_window: c, input_cost_per_1k: i, output_cost_per_1k: o,
      });
      toast("Model registered.", "ok");
      onSaved();
      onClose();
    } catch (x) {
      const k = errInfo(x);
      setErr(k.requestId ? `${k.message} (request id ${k.requestId})` : k.message);
    } finally { setBusy(false); }
  }

  return (
    <Dialog open onClose={onClose} title="Register model manually" description="Prefer discovery. Manual entries are not verified against the provider.">
      <form onSubmit={submit} className="space-y-4">
        <Field label="Provider">{(p) => <SelectField {...p} value={providerId} onChange={(e) => setProviderId(e.target.value)}>{providers.map((x) => <option key={x.id} value={x.id}>{x.name}</option>)}</SelectField>}</Field>
        <Field label="Model name" hint="Exactly as the provider expects it.">{(p) => <Input {...p} value={name} onChange={(e) => setName(e.target.value)} required />}</Field>
        <Field label="Capabilities" hint="Comma separated, e.g. chat, embeddings.">{(p) => <Input {...p} value={caps} onChange={(e) => setCaps(e.target.value)} />}</Field>
        <div className="grid grid-cols-3 gap-3">
          <Field label="Context tokens">{(p) => <Input {...p} inputMode="numeric" value={ctx} onChange={(e) => setCtx(e.target.value)} />}</Field>
          <Field label="In USD / 1k">{(p) => <Input {...p} inputMode="decimal" value={inCost} onChange={(e) => setInCost(e.target.value)} />}</Field>
          <Field label="Out USD / 1k">{(p) => <Input {...p} inputMode="decimal" value={outCost} onChange={(e) => setOutCost(e.target.value)} />}</Field>
        </div>
        {err && <p role="alert" className="text-sm text-danger">{err}</p>}
        <div className="flex justify-end gap-2">
          <Button onClick={onClose}>Cancel</Button>
          <Button type="submit" variant="primary" loading={busy}>Register</Button>
        </div>
      </form>
    </Dialog>
  );
}

export function RegistryPanel({ res, providers, canManage, onChanged }: { res: Resource<ModelOut[]>; providers: ProviderOut[]; canManage: boolean; onChanged: () => void }) {
  const { toast } = useToast();
  const [provider, setProvider] = useState("");
  const [enabled, setEnabled] = useState("");
  const [q, setQ] = useState("");
  const [busy, setBusy] = useState<string | null>(null);
  const [adding, setAdding] = useState(false);
  const [del, setDel] = useState<ModelOut | null>(null);

  const items = useMemo(() => {
    const needle = q.trim().toLowerCase();
    return (res.data ?? []).filter((m) =>
      (!provider || m.provider_id === provider) &&
      (!enabled || String(m.enabled) === enabled) &&
      (!needle || `${m.name} ${m.display_name} ${m.capabilities.join(" ")}`.toLowerCase().includes(needle)),
    );
  }, [res.data, provider, enabled, q]);

  async function act(key: string, fn: () => Promise<void>) {
    setBusy(key);
    try { await fn(); onChanged(); } catch (x) {
      const i = errInfo(x);
      toast(`${i.message}${i.requestId ? ` (request id ${i.requestId})` : ""}`, "error");
    } finally { setBusy(null); }
  }

  if (res.loading && !res.data) return <LoadingState label="Loading model registry" lines={5} />;
  if (res.error && !res.data) return <ErrBox error={res.error} onRetry={res.reload} />;
  const total = res.data?.length ?? 0;

  return (
    <div className="space-y-4">
      {res.error && <ErrBox error={res.error} title="Refresh failed" onRetry={res.reload} />}
      <div className="flex flex-wrap items-end gap-3">
        <div className="w-full sm:w-56"><Field label="Search">{(p) => <Input {...p} type="search" value={q} onChange={(e) => setQ(e.target.value)} placeholder="name or capability" />}</Field></div>
        <div className="w-full sm:w-48"><Field label="Provider">{(p) => <SelectField {...p} value={provider} onChange={(e) => setProvider(e.target.value)}><option value="">All</option>{providers.map((x) => <option key={x.id} value={x.id}>{x.name}</option>)}</SelectField>}</Field></div>
        <div className="w-full sm:w-36"><Field label="State">{(p) => <SelectField {...p} value={enabled} onChange={(e) => setEnabled(e.target.value)}><option value="">All</option><option value="true">Enabled</option><option value="false">Disabled</option></SelectField>}</Field></div>
        {canManage && <Button size="sm" className="sm:ml-auto" disabled={providers.length === 0} onClick={() => setAdding(true)}>Register manually</Button>}
      </div>

      {total === 0 ? (
        <EmptyState title="No models registered" description="Add a provider, then run discovery to list the models it actually serves. Model IDs are never hardcoded." />
      ) : items.length === 0 ? (
        <EmptyState title="No models match these filters" action={<Button size="sm" onClick={() => { setQ(""); setProvider(""); setEnabled(""); }}>Clear filters</Button>} />
      ) : (
        <Table caption="Model registry">
          <THead><tr><Th>Model</Th><Th>Provider</Th><Th>Capabilities</Th><Th className="text-right">Context</Th><Th className="text-right">USD / 1k in/out</Th><Th>Health</Th><Th>Enabled</Th>{canManage && <Th><span className="sr-only">Actions</span></Th>}</tr></THead>
          <TBody>
            {items.map((m) => (
              <Tr key={m.id}>
                <Td>
                  <div className="font-medium">{m.display_name || m.name}</div>
                  <div className="font-mono text-xs text-muted">{m.name}</div>
                  <div className="mt-1 flex gap-1"><Badge>{m.source}</Badge>{m.simulated && <SimulatedBadge />}</div>
                </Td>
                <Td>{m.provider_name}</Td>
                <Td><div className="flex flex-wrap gap-1">{m.capabilities.length ? m.capabilities.map((c) => <Badge key={c}>{c}</Badge>) : <span className="text-muted">none listed</span>}</div></Td>
                <Td className="text-right tabular-nums">{ctxLabel(m.context_window)}</Td>
                <Td className="text-right tabular-nums">{m.input_cost_per_1k} / {m.output_cost_per_1k}</Td>
                <Td><StatusBadge status={m.health} /></Td>
                <Td>
                  <label className="inline-flex items-center gap-2 text-xs">
                    <input type="checkbox" checked={m.enabled} disabled={!canManage || busy === m.id} onChange={() => act(m.id, async () => { await modelsApi.updateModel(m.id, { enabled: !m.enabled }); })} className="size-4 accent-[var(--color-accent)]" />
                    <span>{m.enabled ? "on" : "off"}</span>
                    <span className="sr-only"> {m.display_name || m.name}</span>
                  </label>
                </Td>
                {canManage && <Td><Button size="sm" variant="ghost" onClick={() => setDel(m)}>Remove</Button></Td>}
              </Tr>
            ))}
          </TBody>
        </Table>
      )}
      <p className="text-xs text-muted">Showing {items.length} of {total}. Costs are as configured on the model; they are not verified with the provider.</p>

      {adding && <AddModelDialog providers={providers} onClose={() => setAdding(false)} onSaved={onChanged} />}
      <Dialog
        open={del !== null}
        onClose={() => setDel(null)}
        title={`Remove ${del?.display_name || del?.name || "model"}?`}
        description="It is removed from the registry only; the provider is unchanged. Discovery may add it again."
        footer={<><Button onClick={() => setDel(null)}>Cancel</Button><Button variant="danger" loading={busy === "del"} onClick={() => del && act("del", async () => { await modelsApi.deleteModel(del.id); toast("Model removed.", "ok"); setDel(null); })}>Remove model</Button></>}
      />
    </div>
  );
}
