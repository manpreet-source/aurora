"use client";
import { useState } from "react";
import { Badge, Card, Tabs } from "@/components/ui";
import { cognitiveApi } from "./api";
import { OverviewPanel } from "./OverviewPanel";
import { RegistryPanel } from "./RegistryPanel";
import { KnowledgeLimitsPanel, TracePanel, UncertaintyPanel } from "./ToolsPanel";
import { useLoad } from "./use-load";

/** Fixed text mirrored from the backend contract (NO_CONSCIOUSNESS_STATEMENT); the live API value is shown when loaded. */
const STATEMENT =
  "AURORA's cognitive functions are statistical measurements over its own logged outputs and human/benchmark judgements. They do not indicate consciousness, sentience, self-awareness, or understanding.";

export function CognitiveView() {
  const [tab, setTab] = useState("overview");
  const me = useLoad((s) => cognitiveApi.me(s));
  const sa = useLoad((s) => cognitiveApi.selfAssessment(s));
  const perms = new Set(me.data?.permissions ?? []);
  const canRun = perms.has("cognitive:run") || perms.has("*");
  return (
    <div className="mx-auto w-full max-w-6xl space-y-6 px-4 py-6 sm:px-6">
      <header className="space-y-2">
        <div className="flex flex-wrap items-center gap-2">
          <h1 className="text-2xl font-semibold tracking-tight">Cognitive research</h1>
          <Badge tone="warm">Research maturity</Badge>
        </div>
        <p className="max-w-2xl text-sm text-muted">
          Observable measurements of how well AURORA&apos;s outputs match reality: calibration, self-assessment, uncertainty and knowledge limits, computed from stored records.
        </p>
      </header>
      <Card className="border-accent/30" role="note" aria-label="No consciousness claim">
        <h2 className="text-sm font-semibold text-text">What this page does not claim</h2>
        <p className="mt-1 text-sm text-muted">{sa.data?.statement ?? STATEMENT}</p>
      </Card>
      <Tabs label="Cognitive sections" value={tab} onChange={setTab} items={[
        { id: "overview", label: "Assessment and calibration", content: <OverviewPanel /> },
        { id: "uncertainty", label: "Uncertainty", content: <UncertaintyPanel canRun={canRun} /> },
        { id: "limits", label: "Knowledge limits", content: <KnowledgeLimitsPanel canRun={canRun} /> },
        { id: "trace", label: "Trace summary", content: <TracePanel canRun={canRun} /> },
        { id: "registry", label: "BCI registry", content: <RegistryPanel canRun={canRun} /> },
      ]} />
    </div>
  );
}
