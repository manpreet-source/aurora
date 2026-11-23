"use client";
import { useState } from "react";
import { Tabs } from "@/components/ui/Tabs";
import { can, securityApi, useLoad } from "./api";
import { ApprovalsPanel } from "./ApprovalsPanel";
import { ApprovalInbox } from "./ApprovalInbox";
import { AuditPanel } from "./AuditPanel";
import { FindingsPanel } from "./FindingsPanel";
import { IncidentPanel } from "./IncidentPanel";
import { OverviewPanel } from "./OverviewPanel";
import { PoliciesPanel } from "./PoliciesPanel";
import { ErrBox } from "./shared";

export function SecurityView() {
  const me = useLoad((s) => securityApi.me(s), "me");
  const [tab, setTab] = useState("overview");
  const perms = me.data?.permissions;
  const [pending, setPending] = useState<number | null>(null);

  return (
    <div className="mx-auto w-full max-w-6xl space-y-6 px-4 py-8 sm:px-6">
      <header>
        <h1 className="text-2xl font-semibold tracking-tight">Security</h1>
        <p className="mt-1 max-w-2xl text-sm text-muted">
          Policies, approvals, the STOP switch, injection findings and the tamper-evident audit log. The model is never the authority on permissions; every
          decision here is made by the server.
        </p>
      </header>
      {me.error && !me.data ? <ErrBox error={me.error} onRetry={me.reload} title="Could not load your permissions" /> : (
        <Tabs
          label="Security sections" value={tab} onChange={setTab}
          items={[
            { id: "overview", label: "Overview & STOP", content: <OverviewPanel canStop={can(perms, "security:stop")} onChanged={() => undefined} /> },
            { id: "policies", label: "Policies", content: <PoliciesPanel canManage={can(perms, "security:manage")} /> },
            { id: "inbox", label: pending ? `Approval inbox (${pending})` : "Approval inbox", content: <ApprovalInbox canApprove={can(perms, "security:approve")} userId={me.data?.user.id ?? null} onCount={setPending} /> },
            { id: "incidents", label: "Incident controls", content: <IncidentPanel perms={perms} onGoToStop={() => setTab("overview")} /> },
            { id: "approvals", label: "Approval history", content: <ApprovalsPanel canApprove={can(perms, "security:approve")} userId={me.data?.user.id ?? null} /> },
            { id: "findings", label: "Findings & scanner", content: <FindingsPanel /> },
            { id: "audit", label: "Audit log", content: <AuditPanel /> },
          ]}
        />
      )}
    </div>
  );
}
