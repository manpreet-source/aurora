"use client";
import { can } from "@/lib/api/permissions";
import { useState } from "react";
import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { Tabs } from "@/components/ui/Tabs";
import { useToast } from "@/components/ui/Toast";
import type { DiscoveryOut } from "@/lib/api/types";
import { errInfo, modelsApi, useResource } from "./api";
import { CategoriesPanel } from "./CategoriesPanel";
import { CircuitsPanel } from "./CircuitsPanel";
import { ComputePanel } from "./ComputePanel";
import { HubPanel } from "./HubPanel";
import { ProvidersPanel } from "./ProvidersPanel";
import { RegistryPanel } from "./RegistryPanel";
import { RoutingPanel } from "./RoutingPanel";

export function ModelsView() {
  const { toast } = useToast();
  const [tab, setTab] = useState("providers");
  const [discovering, setDiscovering] = useState(false);
  const [report, setReport] = useState<DiscoveryOut | null>(null);

  const me = useResource((s) => modelsApi.permissions(s));
  const providers = useResource((s) => modelsApi.providers(s));
  const models = useResource((s) => modelsApi.models({}, s));
  const policy = useResource((s) => modelsApi.policy(s));
  const circuits = useResource((s) => modelsApi.circuits(s));

  const canManage = can(me.data?.permissions, "models:manage");
  const reloadAll = () => { providers.reload(); models.reload(); policy.reload(); circuits.reload(); };

  async function discover() {
    setDiscovering(true);
    try {
      const r = await modelsApi.discover();
      setReport(r);
      toast(`Discovery finished: ${r.models_added} added, ${r.models_updated} updated.`, r.errors.length ? "info" : "ok");
      reloadAll();
    } catch (x) {
      const i = errInfo(x);
      toast(`Discovery failed: ${i.message}${i.requestId ? ` (request id ${i.requestId})` : ""}`, "error");
    } finally { setDiscovering(false); }
  }

  const real = (models.data ?? []).filter((m) => !m.simulated && m.enabled).length;

  return (
    <div className="mx-auto w-full max-w-7xl space-y-6 px-4 py-6 sm:px-6">
      <header className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight">Models</h1>
          <p className="mt-1 max-w-2xl text-sm text-muted">Providers, discovered models and how requests are routed. Everything here is read from the gateway; nothing is assumed.</p>
          {models.data && (
            <p className="mt-2 flex flex-wrap items-center gap-2 text-xs text-muted">
              <Badge tone={real > 0 ? "ok" : "warm"}>{real > 0 ? `${real} real model${real === 1 ? "" : "s"} enabled` : "no real model enabled"}</Badge>
              {real === 0 && <span>Chat answers will come from the simulated local fallback until a provider is configured and discovered.</span>}
            </p>
          )}
        </div>
        {canManage && <Button variant="primary" loading={discovering} onClick={discover}>Discover models</Button>}
      </header>

      {report && (
        <div role="status" className="rounded-(--radius-card) border border-line bg-surface/60 p-4 text-sm">
          <div className="flex items-start justify-between gap-3">
            <p>Last discovery: {report.providers_checked} provider{report.providers_checked === 1 ? "" : "s"} checked, {report.models_added} added, {report.models_updated} updated.</p>
            <Button size="sm" variant="ghost" onClick={() => setReport(null)}>Dismiss</Button>
          </div>
          {report.errors.length > 0 && (
            <ul className="mt-2 space-y-1 text-xs text-warm">
              {report.errors.map((e, i) => <li key={i}>{Object.entries(e).map(([k, v]) => `${k}: ${v}`).join(" · ")}</li>)}
            </ul>
          )}
        </div>
      )}
      {me.data && !canManage && <p className="text-xs text-muted">Read-only view: changing providers, models or routing needs the models:manage permission.</p>}

      <Tabs
        label="Model management"
        value={tab}
        onChange={setTab}
        items={[
          { id: "providers", label: "Providers", content: <ProvidersPanel res={providers} canManage={canManage} onChanged={reloadAll} /> },
          { id: "registry", label: "Registry", content: <RegistryPanel res={models} providers={providers.data ?? []} canManage={canManage} onChanged={reloadAll} /> },
          { id: "routing", label: "Routing policy", content: <RoutingPanel res={policy} models={models.data ?? []} canManage={canManage} onChanged={reloadAll} /> },
          { id: "categories", label: "Embedding, vision, speech", content: <CategoriesPanel models={models} /> },
          { id: "hub", label: "Hugging Face", content: <HubPanel canPlan={can(me.data?.permissions, "hf:manage")} /> },
          { id: "compute", label: "Compute and GPU", content: <ComputePanel providers={providers} /> },
          { id: "circuits", label: "Circuit breakers", content: <CircuitsPanel res={circuits} /> },
        ]}
      />
    </div>
  );
}
