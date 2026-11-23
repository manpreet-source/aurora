"use client";
import { useEffect, useState } from "react";
import { Button } from "@/components/ui/Button";
import { Card, CardHeader } from "@/components/ui/Card";
import { Field } from "@/components/ui/Input";
import { LoadingState } from "@/components/ui/Skeleton";
import { useToast } from "@/components/ui/Toast";
import type { ModelOut, RoutingPolicyOut, RoutingStrategy, UUID } from "@/lib/api/types";
import { errInfo, modelsApi, type Resource } from "./api";
import { ErrBox, SelectField } from "./shared";

const STRATEGIES: Array<{ id: RoutingStrategy; label: string; text: string }> = [
  { id: "local_first", label: "Local first", text: "Prefer self-hosted models; use external providers only when needed." },
  { id: "cost", label: "Lowest cost", text: "Prefer the cheapest eligible model by configured per-token cost." },
  { id: "latency", label: "Lowest latency", text: "Prefer the model with the best observed latency." },
  { id: "quality", label: "Highest quality", text: "Prefer the most capable eligible model." },
];

export function RoutingPanel({ res, models, canManage, onChanged }: { res: Resource<RoutingPolicyOut>; models: ModelOut[]; canManage: boolean; onChanged: () => void }) {
  const { toast } = useToast();
  const [strategy, setStrategy] = useState<RoutingStrategy>("local_first");
  const [def, setDef] = useState<UUID | "">("");
  const [pref, setPref] = useState<UUID[]>([]);
  const [sim, setSim] = useState(false);
  const [busy, setBusy] = useState(false);
  const server = res.data;

  useEffect(() => {
    if (!server) return;
    setStrategy(server.strategy);
    setDef(server.default_model_id ?? "");
    setPref(server.preference);
    setSim(server.allow_simulated_fallback);
  }, [server]);

  if (res.loading && !server) return <LoadingState label="Loading routing policy" lines={4} />;
  if (res.error && !server) return <ErrBox error={res.error} onRetry={res.reload} />;
  if (!server) return null;

  const byId = new Map(models.map((m) => [m.id, m]));
  const label = (id: UUID) => { const m = byId.get(id); return m ? `${m.display_name || m.name} (${m.provider_name})` : `unknown model ${id.slice(0, 8)}`; };
  const dirty = strategy !== server.strategy || (def || null) !== server.default_model_id || sim !== server.allow_simulated_fallback || pref.join() !== server.preference.join();
  const addable = models.filter((m) => m.enabled && !pref.includes(m.id));

  function move(i: number, d: -1 | 1) {
    const j = i + d;
    if (j < 0 || j >= pref.length) return;
    const n = [...pref];
    [n[i], n[j]] = [n[j]!, n[i]!];
    setPref(n);
  }

  async function save() {
    setBusy(true);
    try {
      await modelsApi.updatePolicy({ strategy, default_model_id: def || null, preference: pref, allow_simulated_fallback: sim });
      toast("Routing policy saved.", "ok");
      onChanged();
    } catch (x) {
      const i = errInfo(x);
      toast(`${i.message}${i.requestId ? ` (request id ${i.requestId})` : ""}`, "error");
    } finally { setBusy(false); }
  }

  return (
    <div className="grid gap-4 lg:grid-cols-2">
      <Card>
        <CardHeader title="Strategy" description="How the gateway picks a model when the request does not name one." />
        <fieldset disabled={!canManage} className="space-y-2">
          <legend className="sr-only">Routing strategy</legend>
          {STRATEGIES.map((s) => (
            <label key={s.id} className={`flex cursor-pointer gap-3 rounded-lg border p-3 ${strategy === s.id ? "border-accent/50 bg-accent/5" : "border-line"}`}>
              <input type="radio" name="strategy" checked={strategy === s.id} onChange={() => setStrategy(s.id)} className="mt-1 accent-[var(--color-accent)]" />
              <span><span className="block text-sm font-medium">{s.label}</span><span className="text-xs text-muted">{s.text}</span></span>
            </label>
          ))}
        </fieldset>
      </Card>

      <Card className="space-y-4">
        <CardHeader title="Default and fallback" description="The default is tried first; the order below is the fallback chain." />
        <Field label="Default model">
          {(p) => (
            <SelectField {...p} value={def} disabled={!canManage} onChange={(e) => setDef(e.target.value)}>
              <option value="">None (use strategy)</option>
              {models.filter((m) => m.enabled || m.id === def).map((m) => <option key={m.id} value={m.id}>{label(m.id)}{m.simulated ? " [simulated]" : ""}</option>)}
            </SelectField>
          )}
        </Field>
        <label className="flex items-start gap-3 text-sm">
          <input type="checkbox" checked={sim} disabled={!canManage} onChange={(e) => setSim(e.target.checked)} className="mt-1 size-4 accent-[var(--color-accent)]" />
          <span>Allow simulated fallback<span className="block text-xs text-muted">When every real model fails, answer from the deterministic local fallback. Replies are labelled simulated. Off means the request fails instead.</span></span>
        </label>
        <div>
          <h3 className="mb-2 text-xs font-medium text-muted">Preference order</h3>
          {pref.length === 0 ? <p className="text-sm text-muted">No explicit order; strategy decides.</p> : (
            <ol className="space-y-1.5">
              {pref.map((id, i) => (
                <li key={id} className="flex items-center gap-2 rounded-lg border border-line px-3 py-1.5 text-sm">
                  <span className="w-5 text-xs tabular-nums text-muted">{i + 1}</span>
                  <span className="min-w-0 flex-1 truncate">{label(id)}</span>
                  {canManage && (
                    <>
                      <Button size="sm" variant="ghost" aria-label={`Move ${label(id)} up`} disabled={i === 0} onClick={() => move(i, -1)}>Up</Button>
                      <Button size="sm" variant="ghost" aria-label={`Move ${label(id)} down`} disabled={i === pref.length - 1} onClick={() => move(i, 1)}>Down</Button>
                      <Button size="sm" variant="ghost" aria-label={`Remove ${label(id)} from order`} onClick={() => setPref(pref.filter((x) => x !== id))}>Remove</Button>
                    </>
                  )}
                </li>
              ))}
            </ol>
          )}
          {canManage && addable.length > 0 && (
            <div className="mt-2 max-w-xs">
              <SelectField aria-label="Add model to preference order" value="" onChange={(e) => e.target.value && setPref([...pref, e.target.value])}>
                <option value="">Add model to order…</option>
                {addable.map((m) => <option key={m.id} value={m.id}>{label(m.id)}</option>)}
              </SelectField>
            </div>
          )}
        </div>
        {canManage ? (
          <div className="flex gap-2 pt-1">
            <Button variant="primary" disabled={!dirty} loading={busy} onClick={save}>Save policy</Button>
            <Button disabled={!dirty || busy} onClick={() => { setStrategy(server.strategy); setDef(server.default_model_id ?? ""); setPref(server.preference); setSim(server.allow_simulated_fallback); }}>Discard changes</Button>
          </div>
        ) : <p className="text-xs text-muted">Read-only: editing needs the models:manage permission.</p>}
      </Card>
    </div>
  );
}
