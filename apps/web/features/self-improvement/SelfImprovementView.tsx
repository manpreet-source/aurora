"use client";
import { useState } from "react";
import { Tabs } from "@/components/ui/Tabs";
import { can, selfApi, useLoad } from "./api";
import { BaselinePanel, WeaknessPanel } from "./OverviewPanel";
import { ProposalsPanel, type Caps } from "./ProposalsPanel";
import { ReleasesPanel } from "./ReleasesPanel";
import { ErrBox } from "./shared";
import { TrainingPanel } from "./TrainingPanel";

export function SelfImprovementView() {
  const me = useLoad((s) => selfApi.me(s), "me");
  const [tab, setTab] = useState("baseline");
  const [draft, setDraft] = useState<{ proposalId: string; approvalId: string | null } | null>(null);
  const perms = me.data?.permissions;
  const caps: Caps = {
    propose: can(perms, "evolution:propose"), review: can(perms, "evolution:review"), approve: can(perms, "evolution:approve"),
    release: can(perms, "evolution:release"), rollback: can(perms, "evolution:rollback"), userId: me.data?.user.id ?? null,
  };

  return (
    <div className="mx-auto w-full max-w-6xl space-y-6 px-4 py-8 sm:px-6">
      <header>
        <h1 className="text-2xl font-semibold tracking-tight">Self-improvement</h1>
        <p className="mt-1 max-w-3xl text-sm text-muted">
          A controlled loop: observe real failures, propose a change, benchmark it against a baseline, review its security, get a bound human approval, release in stages, monitor, and roll back.
          Only prompt, config and routing changes can be released; generated code runs in the sandbox and is never deployed. Nothing modifies production on its own, and every figure comes from stored records.
        </p>
      </header>
      {me.error && !me.data ? <ErrBox error={me.error} onRetry={me.reload} title="Could not load your permissions" /> : (
        <Tabs
          label="Self-improvement sections" value={tab} onChange={setTab}
          items={[
            { id: "baseline", label: "Baseline and weaknesses", content: <div className="space-y-6"><BaselinePanel /><WeaknessPanel canScan={caps.propose} /></div> },
            { id: "proposals", label: "Proposals and pipeline", content: <ProposalsPanel caps={caps} onStartRelease={(proposalId, approvalId) => { setDraft({ proposalId, approvalId }); setTab("releases"); }} /> },
            { id: "releases", label: "Releases and rollback", content: <ReleasesPanel caps={caps} draft={draft} clearDraft={() => setDraft(null)} /> },
            { id: "training", label: "Training", content: <TrainingPanel caps={{ run: can(perms, "training:run"), manage: can(perms, "training:manage") }} /> },
          ]}
        />
      )}
    </div>
  );
}
