"use client";
import { useState } from "react";
import { SimulatedBadge } from "@/components/shell/SimulatedBadge";
import { Button } from "@/components/ui/Button";
import { Card, CardHeader } from "@/components/ui/Card";
import { EmptyState } from "@/components/ui/EmptyState";
import { Field, Input, Textarea } from "@/components/ui/Input";
import { LoadingState } from "@/components/ui/Skeleton";
import { useToast } from "@/components/ui/Toast";
import { useCursorList } from "@/lib/api/hooks/use-cursor-list";
import { usePolling } from "@/lib/api/hooks/use-polling";
import { agentsApi, toErr } from "./api";
import { InvokeForm } from "./InvokeForm";
import { isActiveStatus, toggle } from "./logic";
import { CheckList, ErrBox, Select, StatusBadge, when } from "./shared";
import type { RunLimits, WorkflowOut } from "./types";

const LIMITS: RunLimits = { max_steps: 20, max_tool_calls: 30, max_depth: 3, max_messages: 200, max_seconds: 300 };

export function WorkflowPanel({ onOpenRun }: { onOpenRun: (runId: string) => void }) {
  const agents = usePolling((s) => agentsApi.list({ status: "enabled" }, s), { deps: ["enabled-agents"] });
  const enabled = agents.data?.items ?? [];
  return (
    <div className="grid gap-4 lg:grid-cols-2">
      <SingleTask agents={enabled} loading={agents.loading} error={agents.error} retry={agents.refetch} />
      <Supervisor agents={enabled} onOpenRun={onOpenRun} />
    </div>
  );
}

function SingleTask({ agents, loading, error, retry }: { agents: { key: string; name: string; status: "enabled" | "draft" | "disabled" | "retired"; builtin: boolean }[]; loading: boolean; error: unknown; retry: () => void }) {
  const [key, setKey] = useState("");
  const sel = agents.find((a) => a.key === key) ?? agents[0];
  return (
    <Card>
      <CardHeader title="Assign to one agent" description="Runs a single bounded invocation and shows its real result." />
      {loading ? <LoadingState label="Loading agents" /> : error ? <ErrBox error={error} onRetry={retry} /> : !sel ? <EmptyState title="No enabled agents" description="Enable an agent in the Agents tab first." /> : (
        <div className="space-y-3">
          <Select label="Agent" value={sel.key} onChange={setKey} options={agents.map((a) => [a.key, `${a.name} (${a.key})`] as const)} />
          <InvokeForm key={sel.key} agent={sel} />
        </div>
      )}
    </Card>
  );
}

function Supervisor({ agents, onOpenRun }: { agents: { key: string; name: string }[]; onOpenRun: (id: string) => void }) {
  const { toast } = useToast();
  const [goal, setGoal] = useState("");
  const [picked, setPicked] = useState<string[]>([]);
  const [limits, setLimits] = useState(LIMITS);
  const [plan, setPlan] = useState(false);
  const [busy, setBusy] = useState(false);
  const list = useCursorList((cursor, s) => agentsApi.workflows({ cursor }, s), (w) => w.id, []);
  const valid = limits.max_steps >= 1 && limits.max_steps <= 200 && limits.max_depth >= 0 && limits.max_depth <= 8 && limits.max_seconds > 0 && limits.max_seconds <= 3600;

  async function start() {
    setBusy(true);
    try {
      const w = await agentsApi.startWorkflow({ goal, agents: picked, limits, require_plan_approval: plan });
      toast("Supervisor workflow started.", "ok");
      setGoal("");
      await list.reload();
      onOpenRun(w.run_id);
    } catch (e) { toast(toErr(e).message, "error"); } finally { setBusy(false); }
  }
  return (
    <Card>
      <CardHeader title="Supervisor workflow" description="Plan, delegate, collect, evaluate, synthesise, within hard limits." />
      <form className="space-y-3" onSubmit={(e) => { e.preventDefault(); void start(); }}>
        <Field label="Goal">{(p) => <Textarea {...p} value={goal} maxLength={8000} onChange={(e) => setGoal(e.target.value)} />}</Field>
        <CheckList legend="Allowed worker agents (none selected = all enabled)" items={agents.map((a) => [a.key, a.name] as const)} selected={picked} onToggle={(v) => setPicked((p) => toggle(p, v))} />
        <div className="grid grid-cols-2 gap-3">
          <Field label="Max steps">{(p) => <Input {...p} type="number" value={limits.max_steps} onChange={(e) => setLimits({ ...limits, max_steps: Number(e.target.value) })} />}</Field>
          <Field label="Max depth">{(p) => <Input {...p} type="number" value={limits.max_depth} onChange={(e) => setLimits({ ...limits, max_depth: Number(e.target.value) })} />}</Field>
          <Field label="Max tool calls">{(p) => <Input {...p} type="number" value={limits.max_tool_calls} onChange={(e) => setLimits({ ...limits, max_tool_calls: Number(e.target.value) })} />}</Field>
          <Field label="Max seconds">{(p) => <Input {...p} type="number" value={limits.max_seconds} onChange={(e) => setLimits({ ...limits, max_seconds: Number(e.target.value) })} />}</Field>
        </div>
        <label className="flex items-center gap-2 text-sm"><input type="checkbox" className="size-4 accent-accent" checked={plan} onChange={(e) => setPlan(e.target.checked)} />Require human approval of the plan</label>
        <Button type="submit" variant="primary" loading={busy} disabled={!goal.trim() || !valid}>Start workflow</Button>
      </form>
      <h3 className="mb-2 mt-5 text-xs font-medium text-muted">Recent workflows</h3>
      {list.loading ? <LoadingState label="Loading workflows" /> : list.error ? <ErrBox error={list.error} onRetry={list.reload} /> : list.items.length === 0 ? <p className="text-sm text-muted">No workflows yet.</p> : (
        <ul className="space-y-2">{list.items.map((w) => <WorkflowRow key={w.id} w={w} onOpenRun={onOpenRun} onChanged={list.reload} />)}</ul>
      )}
    </Card>
  );
}

function WorkflowRow({ w: initial, onOpenRun, onChanged }: { w: WorkflowOut; onOpenRun: (id: string) => void; onChanged: () => void }) {
  const { toast } = useToast();
  const live = usePolling((s) => agentsApi.workflow(initial.id, s), { deps: ["wf", initial.id], intervalMs: isActiveStatus(initial.status) ? 3000 : null, stopWhen: (x) => !isActiveStatus(x.status) });
  const w = live.data ?? initial;
  const [approval, setApproval] = useState("");
  async function run(fn: () => Promise<unknown>, ok: string) {
    try { await fn(); toast(ok, "ok"); await live.refetch(); onChanged(); } catch (e) { toast(toErr(e).message, "error"); }
  }
  return (
    <li className="rounded-lg border border-line p-3 text-sm">
      <p className="line-clamp-2 font-medium">{w.goal}</p>
      <p className="mt-1 flex flex-wrap items-center gap-2 text-xs text-muted"><StatusBadge s={w.status} /><span>phase {w.phase}</span><span>step {w.step_count}/{w.max_steps}</span><span>{when(w.created_at)}</span>{w.simulated && <SimulatedBadge />}</p>
      <div className="mt-2 flex flex-wrap items-end gap-2">
        <Button size="sm" onClick={() => onOpenRun(w.run_id)}>View run</Button>
        {isActiveStatus(w.status) && <Button size="sm" variant="danger" onClick={() => run(() => agentsApi.cancelWorkflow(w.id), "Workflow cancelled.")}>Cancel</Button>}
        {w.status === "waiting_approval" && (
          <form className="flex items-end gap-2" onSubmit={(e) => { e.preventDefault(); void run(() => agentsApi.resumeWorkflow(w.id, approval.trim()), "Workflow resumed."); }}>
            <Field label="Approval id (from Security)">{(p) => <Input {...p} value={approval} onChange={(e) => setApproval(e.target.value)} className="h-8 w-56 font-mono text-xs" />}</Field>
            <Button size="sm" type="submit" disabled={!approval.trim()}>Resume</Button>
          </form>
        )}
      </div>
      {w.pending_approval_id && <p className="mt-1 font-mono text-[11px] text-muted break-all">pending approval {w.pending_approval_id}</p>}
    </li>
  );
}
