"use client";
import { useState } from "react";
import { Badge, Card, ErrorState, Skeleton, Tabs } from "@/components/ui";
import { SimulatedBadge } from "@/components/shell/SimulatedBadge";
import { simApi } from "./api";
import { BuilderTab } from "./BuilderTab";
import { CompareTab } from "./CompareTab";
import { HistoryTab } from "./HistoryTab";
import { ResultsTab } from "./ResultsTab";
import { ScenariosTab } from "./ScenariosTab";
import type { ScenarioOut } from "./types";
import { useLoad } from "./use-load";

export function SimulatorApp() {
  const me = useLoad((s) => simApi.me(s), []);
  const status = useLoad((s) => simApi.status(s), []);
  const domains = useLoad((s) => simApi.domains(s), []);
  const [tab, setTab] = useState("build");
  const [runId, setRunId] = useState<string | null>(null);
  const [selected, setSelected] = useState<string[]>([]);
  const [bump, setBump] = useState(0);

  const perms = new Set(me.data?.permissions ?? []);
  const canRun = perms.has("sim:run");
  const canManage = perms.has("sim:manage");

  async function runScenario(s: ScenarioOut, seed: number, asyncTask = false) {
    const r = await simApi.run(s.id, seed, asyncTask);
    setRunId(r.id);
    setBump((b) => b + 1);
    setTab("results");
  }
  const toggle = (id: string) => setSelected((cur) => (cur.includes(id) ? cur.filter((x) => x !== id) : cur.length < 10 ? [...cur, id] : cur));

  return (
    <div className="mx-auto max-w-6xl space-y-5">
      <header className="space-y-2">
        <div className="flex flex-wrap items-center gap-3">
          <h1 className="text-2xl font-semibold tracking-tight">Reality Simulator</h1>
          <SimulatedBadge label="simulation only" />
        </div>
        <p className="max-w-3xl text-sm text-muted">
          Seeded, reproducible runs of documented models. Same scenario and seed give the same result. Outputs show what a model does under stated assumptions; they are not measurements or predictions of real events.
        </p>
        {status.data && (
          <p className="flex flex-wrap items-center gap-2 text-xs text-muted">
            <span>{status.data.domains} domain model{status.data.domains === 1 ? "" : "s"} loaded.</span>
            {Object.entries(status.data.external_engines).map(([k, v]) => <Badge key={k} tone={v === "available" ? "ok" : "neutral"}>{k}: {v}</Badge>)}
          </p>
        )}
        {status.error && <p className="text-xs text-muted">Engine status unavailable: {status.error.message}</p>}
      </header>

      {domains.loading && <Skeleton className="h-64 w-full" />}
      {domains.error && <ErrorState title="Could not load simulation domains" message={domains.error.message} requestId={domains.error.requestId} onRetry={domains.reload} />}
      {domains.data && domains.data.length === 0 && (
        <Card><p className="text-sm text-muted"><span className="font-medium text-warm">Unavailable. </span>The backend reports no registered simulation domains, so scenarios cannot be built.</p></Card>
      )}
      {domains.data && domains.data.length > 0 && (
        <Tabs
          label="Simulator sections"
          value={tab}
          onChange={setTab}
          items={[
            { id: "build", label: "Build", content: <BuilderTab domains={domains.data} canRun={canRun} onSaved={() => setBump((b) => b + 1)} onRun={(s, seed) => runScenario(s, seed)} /> },
            { id: "scenarios", label: "Scenarios", content: <ScenariosTab domains={domains.data} canRun={canRun} canManage={canManage} refreshKey={bump} onRun={runScenario} /> },
            { id: "results", label: "Results", content: <ResultsTab runId={runId} /> },
            { id: "history", label: "History", content: <HistoryTab domains={domains.data} selected={selected} onToggle={toggle} onOpen={(id) => { setRunId(id); setTab("results"); }} onCompare={() => setTab("compare")} refreshKey={bump} /> },
            { id: "compare", label: `Compare${selected.length ? ` (${selected.length})` : ""}`, content: <CompareTab runIds={selected} /> },
          ]}
        />
      )}
    </div>
  );
}
