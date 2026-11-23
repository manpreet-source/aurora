"use client";
import { useState } from "react";
import { Tabs } from "@/components/ui/Tabs";
import { AgentsPanel } from "./AgentsPanel";
import { PerformancePanel } from "./PerformancePanel";
import { RulesPanel } from "./RulesPanel";
import { RunsPanel } from "./RunsPanel";
import { WorkflowPanel } from "./WorkflowPanel";

export function AgentsView() {
  const [tab, setTab] = useState("agents");
  const [run, setRun] = useState<string | null>(null);
  return (
      <div className="space-y-5">
        <header>
          <h1 className="text-2xl font-semibold tracking-tight">Agent Network</h1>
          <p className="mt-1 max-w-3xl text-sm text-muted">Bounded agents with explicit scopes. Everything shown comes from the server; metrics need real runs. Outputs from the local fallback model are labelled simulated.</p>
        </header>
        <Tabs label="Agent network sections" value={tab} onChange={setTab} items={[
          { id: "agents", label: "Agents", content: <AgentsPanel /> },
          { id: "tasks", label: "Assign task", content: <WorkflowPanel onOpenRun={(id) => { setRun(id); setTab("runs"); }} /> },
          { id: "runs", label: "Runs & delegation", content: <RunsPanel selected={run} onSelect={setRun} /> },
          { id: "perf", label: "Performance", content: <PerformancePanel /> },
          { id: "rules", label: "Collaboration", content: <RulesPanel /> },
        ]} />
      </div>
  );
}
