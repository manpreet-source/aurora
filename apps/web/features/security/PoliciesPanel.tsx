"use client";
import { useState } from "react";
import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { Card, CardHeader } from "@/components/ui/Card";
import { Dialog } from "@/components/ui/Dialog";
import { EmptyState } from "@/components/ui/EmptyState";
import { Field, Input, Textarea } from "@/components/ui/Input";
import { LoadingState } from "@/components/ui/Skeleton";
import { Table, TBody, Td, Th, THead, Tr } from "@/components/ui/Table";
import { useToast } from "@/components/ui/Toast";
import type { Decision, DecisionOut, PolicyOut, RiskLevel } from "@/lib/api/types";
import { securityApi, toErr, useLoad } from "./api";
import { DecisionBadge, ErrBox, RiskBadge, Select } from "./shared";

const RISKS = ["low", "medium", "high", "critical"].map((r) => [r, r] as const);
const DECISIONS = [["allow", "allow"], ["require_approval", "require approval"], ["deny", "deny"]] as const;

function PolicyDialog({ policy, onClose, onSaved }: { policy: PolicyOut | "new" | null; onClose: () => void; onSaved: () => void }) {
  const { toast } = useToast();
  const editing = policy && policy !== "new" ? policy : null;
  const [name, setName] = useState(editing?.name ?? "");
  const [pattern, setPattern] = useState(editing?.action_pattern ?? "");
  const [riskLevel, setRisk] = useState<RiskLevel>(editing?.risk_level ?? "medium");
  const [decision, setDecision] = useState<Decision>(editing?.decision ?? "require_approval");
  const [description, setDescription] = useState(editing?.description ?? "");
  const [busy, setBusy] = useState(false);

  async function save() {
    setBusy(true);
    try {
      if (editing) await securityApi.updatePolicy(editing.id, { risk_level: riskLevel, decision, description });
      else await securityApi.createPolicy({ name: name.trim(), action_pattern: pattern.trim(), risk_level: riskLevel, decision, description });
      toast(editing ? "Policy updated." : "Policy created.", "ok");
      onSaved(); onClose();
    } catch (e) { toast(toErr(e).message, "error"); } finally { setBusy(false); }
  }
  const valid = editing || (name.trim().length >= 2 && pattern.trim().length >= 1);
  return (
    <Dialog
      open={policy !== null} onClose={onClose}
      title={editing ? `Edit policy: ${editing.name}` : "New policy"}
      description="Patterns match actions written as <resource>.<verb>, for example task.run.* or provider.*."
      footer={<><Button variant="ghost" onClick={onClose}>Cancel</Button><Button variant="primary" onClick={save} loading={busy} disabled={!valid}>Save</Button></>}
    >
      <div className="space-y-3">
        {!editing && <>
          <Field label="Name">{(p) => <Input {...p} value={name} maxLength={80} onChange={(e) => setName(e.target.value)} />}</Field>
          <Field label="Action pattern">{(p) => <Input {...p} value={pattern} maxLength={160} onChange={(e) => setPattern(e.target.value)} />}</Field>
        </>}
        <div className="grid grid-cols-2 gap-3">
          <Select label="Risk level" value={riskLevel} onChange={(v) => setRisk(v as RiskLevel)} options={RISKS} />
          <Select label="Decision" value={decision} onChange={(v) => setDecision(v as Decision)} options={DECISIONS} />
        </div>
        <Field label="Description">{(p) => <Textarea {...p} value={description} onChange={(e) => setDescription(e.target.value)} />}</Field>
      </div>
    </Dialog>
  );
}

function Evaluator() {
  const { toast } = useToast();
  const [action, setAction] = useState("");
  const [resource, setResource] = useState("");
  const [busy, setBusy] = useState(false);
  const [res, setRes] = useState<DecisionOut | null>(null);
  async function run() {
    setBusy(true);
    try { setRes(await securityApi.evaluate({ action: action.trim(), resource: resource.trim() || null })); }
    catch (e) { setRes(null); toast(toErr(e).message, "error"); } finally { setBusy(false); }
  }
  return (
    <Card>
      <CardHeader title="Evaluate an action" description="Asks the policy engine what would happen. A require-approval result creates a real approval request." />
      <form onSubmit={(e) => { e.preventDefault(); void run(); }} className="grid gap-3 sm:grid-cols-[1fr_1fr_auto] sm:items-end">
        <Field label="Action">{(p) => <Input {...p} placeholder="task.run.llm.complete" value={action} onChange={(e) => setAction(e.target.value)} />}</Field>
        <Field label="Resource (optional)">{(p) => <Input {...p} value={resource} onChange={(e) => setResource(e.target.value)} />}</Field>
        <Button type="submit" variant="primary" loading={busy} disabled={!action.trim()}>Evaluate</Button>
      </form>
      {res && (
        <div className="mt-4 space-y-2 text-sm" aria-live="polite">
          <div className="flex flex-wrap items-center gap-2"><DecisionBadge d={res.decision} /><RiskBadge level={res.risk_level} />
            {res.approval_id && <span className="font-mono text-xs text-muted">approval {res.approval_id}</span>}</div>
          <ul className="list-disc pl-5 text-muted">{res.reasons.map((r, i) => <li key={i}>{r}</li>)}</ul>
        </div>
      )}
    </Card>
  );
}

export function PoliciesPanel({ canManage }: { canManage: boolean }) {
  const q = useLoad((s) => securityApi.policies(s), "policies");
  const { toast } = useToast();
  const [dlg, setDlg] = useState<PolicyOut | "new" | null>(null);
  const [busyId, setBusyId] = useState<string | null>(null);

  async function toggle(p: PolicyOut) {
    setBusyId(p.id);
    try { await securityApi.updatePolicy(p.id, { enabled: !p.enabled }); q.reload(); }
    catch (e) { toast(toErr(e).message, "error"); } finally { setBusyId(null); }
  }

  return (
    <div className="space-y-4">
      <Card>
        <CardHeader
          title="Policies"
          description="First matching rule decides. Unknown actions are denied by default."
          actions={<Button size="sm" variant="primary" onClick={() => setDlg("new")} disabled={!canManage} title={canManage ? undefined : "Requires security:manage"}>New policy</Button>}
        />
        {q.loading && !q.data ? <LoadingState label="Loading policies" /> : q.error && !q.data ? <ErrBox error={q.error} onRetry={q.reload} /> :
          q.data && q.data.length === 0 ? <EmptyState title="No policies" description="No policies exist for this tenant yet." /> : q.data && (
          <Table caption="Security policies">
            <THead><Tr><Th>Name</Th><Th>Pattern</Th><Th>Decision</Th><Th>Risk</Th><Th>State</Th><Th><span className="sr-only">Actions</span></Th></Tr></THead>
            <TBody>
              {q.data.map((p) => (
                <Tr key={p.id}>
                  <Td><div className="font-medium">{p.name}</div>{p.description && <div className="max-w-xs text-xs text-muted">{p.description}</div>}
                    {p.builtin && <Badge className="mt-1">built-in</Badge>}</Td>
                  <Td className="font-mono text-xs">{p.action_pattern}</Td>
                  <Td><DecisionBadge d={p.decision} /></Td>
                  <Td><RiskBadge level={p.risk_level} /></Td>
                  <Td><Badge tone={p.enabled ? "ok" : "neutral"}>{p.enabled ? "enabled" : "disabled"}</Badge></Td>
                  <Td>
                    <div className="flex gap-2">
                      <Button size="sm" onClick={() => setDlg(p)} disabled={!canManage}>Edit</Button>
                      <Button size="sm" variant="ghost" onClick={() => void toggle(p)} loading={busyId === p.id} disabled={!canManage}>{p.enabled ? "Disable" : "Enable"}</Button>
                    </div>
                  </Td>
                </Tr>
              ))}
            </TBody>
          </Table>
        )}
      </Card>
      <Evaluator />
      {dlg && <PolicyDialog key={dlg === "new" ? "new" : dlg.id} policy={dlg} onClose={() => setDlg(null)} onSaved={q.reload} />}
    </div>
  );
}
