"use client";
import { useState } from "react";
import { Badge } from "@/components/ui/Badge";
import { Tabs } from "@/components/ui/Tabs";
import { usePolling } from "@/lib/api/hooks/use-polling";
import { quantumApi } from "./api";
import { JobsPanel } from "./JobsPanel";
import { LabPanel } from "./LabPanel";
import { ProvidersPanel } from "./ProvidersPanel";
import { AvailBadge, ErrBox } from "./shared";

export function QuantumView() {
  const [tab, setTab] = useState("lab");
  const [refresh, setRefresh] = useState(0);
  const caps = usePolling((s) => quantumApi.capabilities(s));
  const c = caps.data;
  return (
    <div className="space-y-5">
      <header>
        <h1 className="text-2xl font-semibold tracking-tight">Quantum Laboratory</h1>
        <p className="mt-1 max-w-3xl text-sm text-muted">Build circuits and run them on a classical simulator. There is no quantum hardware behind this page.</p>
      </header>

      <section aria-label="Simulation mode" className="rounded-(--radius-card) border border-warm/40 bg-warm/5 p-4">
        <div className="flex flex-wrap items-center gap-2">
          <Badge tone="warm">{c?.mode ?? "simulation"} mode</Badge>
          {c && <span className="text-xs text-muted">up to {c.max_qubits} qubits</span>}
          {c && Object.entries(c.backends).map(([k, a]) => <span key={k} className="flex items-center gap-1 text-xs"><span className="font-mono text-muted">{k}</span><AvailBadge a={a} /></span>)}
        </div>
        <p className="mt-2 text-sm">{c?.statement ?? "Results come from a classical simulation. No quantum hardware is used or implied."}</p>
        {caps.loading && !c && <p className="mt-1 text-xs text-muted" role="status">Loading capabilities from the server.</p>}
      </section>
      {caps.error != null && !c && <ErrBox title="Capabilities unavailable" error={caps.error} onRetry={() => void caps.refetch()} />}

      <Tabs label="Quantum laboratory sections" value={tab} onChange={setTab} items={[
        { id: "lab", label: "Laboratory", content: <LabPanel caps={c} onSubmitted={() => setRefresh((n) => n + 1)} /> },
        { id: "jobs", label: "Job history", content: <JobsPanel refreshKey={refresh} /> },
        { id: "providers", label: "Providers", content: <ProvidersPanel /> },
      ]} />
    </div>
  );
}
