"use client";
import { useState } from "react";
import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { Card } from "@/components/ui/Card";
import { Dialog } from "@/components/ui/Dialog";
import { Field, Input, Textarea } from "@/components/ui/Input";
import { LoadingState } from "@/components/ui/Skeleton";
import { Tabs } from "@/components/ui/Tabs";
import { useToast } from "@/components/ui/Toast";
import { usePolling } from "@/lib/api/hooks/use-polling";
import { agentsApi, toErr } from "./api";
import { HIGH_IMPACT_SCOPES, SCOPES, fmt, splitList, toggle, validateDraft } from "./logic";
import { CheckList, Dl, ErrBox, RiskBadge, Select, StatusBadge, when } from "./shared";
import { InvokeForm } from "./InvokeForm";
import type { AgentOut, AgentUpdate } from "./types";

export function AgentDetail({ id, onChanged, onGone }: { id: string; onChanged: () => void; onGone: () => void }) {
  const { toast } = useToast();
  const q = usePolling((s) => agentsApi.get(id, s), { deps: ["agent", id] });
  const [tab, setTab] = useState("overview");
  const [busy, setBusy] = useState(false);
  const [confirmRetire, setConfirmRetire] = useState(false);
  const a = q.data;

  async function act(fn: () => Promise<unknown>, ok: string) {
    setBusy(true);
    try { await fn(); toast(ok, "ok"); await q.refetch(); onChanged(); } catch (e) { toast(toErr(e).message, "error"); } finally { setBusy(false); }
  }

  if (q.loading && !a) return <Card><LoadingState label="Loading agent" lines={5} /></Card>;
  if (!a) return <ErrBox error={q.error} onRetry={q.refetch} />;
  const retired = a.status === "retired";
  return (
    <Card className="min-w-0 space-y-4">
      <header className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <h2 className="flex flex-wrap items-center gap-2 text-base font-semibold">{a.name} <StatusBadge s={a.status} />{a.builtin && <Badge>roster</Badge>}</h2>
          <p className="font-mono text-xs text-muted">{a.key} · version {a.version}</p>
        </div>
        {!retired && (
          <div className="flex flex-wrap gap-2">
            {a.status === "enabled"
              ? <Button size="sm" loading={busy} onClick={() => act(() => agentsApi.disable(a.id), "Agent disabled.")}>Disable</Button>
              : <Button size="sm" variant="primary" loading={busy} onClick={() => act(() => agentsApi.enable(a.id), "Agent enabled.")}>Enable</Button>}
            <Button size="sm" variant="danger" disabled={busy} onClick={() => setConfirmRetire(true)}>Retire</Button>
          </div>
        )}
      </header>
      <Tabs label="Agent sections" value={tab} onChange={setTab} items={[
        { id: "overview", label: "Permissions", content: <Permissions a={a} /> },
        { id: "configure", label: "Configure", content: retired ? <p className="text-sm text-muted">Retired agents cannot be edited.</p> : <ConfigureForm key={a.version} a={a} onSaved={() => { void q.refetch(); onChanged(); }} /> },
        { id: "perf", label: "Performance", content: <Performance k={a.key} /> },
        { id: "task", label: "Assign task", content: <InvokeForm agent={a} /> },
        { id: "versions", label: "Versions", content: <Versions id={a.id} version={a.version} /> },
      ]} />
      <Dialog open={confirmRetire} onClose={() => setConfirmRetire(false)} title={`Retire ${a.name}?`} description="Retiring is permanent. The agent identity is never reused and the key stays reserved. History is kept."
        footer={<><Button onClick={() => setConfirmRetire(false)}>Cancel</Button><Button variant="danger" onClick={async () => { setConfirmRetire(false); setBusy(true); try { await agentsApi.retire(a.id); toast("Agent retired.", "ok"); onGone(); } catch (e) { toast(toErr(e).message, "error"); } finally { setBusy(false); } }}>Retire agent</Button></>} />
    </Card>
  );
}

function Permissions({ a }: { a: AgentOut }) {
  return (
    <div className="space-y-4 text-sm">
      <p className="rounded-lg border border-line bg-white/3 p-3 text-xs text-muted">An action is allowed only if the agent scope, the invoking user&apos;s role permission and the security policy all allow it. Scopes are never inherited through delegation or templates, and the model never decides permissions.</p>
      <section aria-labelledby="sc"><h3 id="sc" className="mb-1.5 text-xs font-medium text-muted">Scopes</h3>
        {a.scopes.length === 0 ? <p className="text-muted">No scopes: this agent cannot do anything.</p> : (
          <ul className="space-y-1">{a.scopes.map((s) => <li key={s} className="flex flex-wrap items-baseline gap-2"><span className="font-mono text-xs">{s}</span>{HIGH_IMPACT_SCOPES.has(s) && <Badge tone="warm">high impact</Badge>}<span className="text-xs text-muted">{SCOPES.find(([k]) => k === s)?.[1]}</span></li>)}</ul>
        )}
      </section>
      <section aria-labelledby="tl"><h3 id="tl" className="mb-1.5 text-xs font-medium text-muted">Tool allowlist (default deny)</h3>
        {a.tool_allowlist.length === 0 ? <p className="text-muted">No tools allowed.</p> : <p className="flex flex-wrap gap-1.5">{a.tool_allowlist.map((t) => <Badge key={t}>{t}</Badge>)}</p>}
      </section>
      <Dl rows={[
        ["Risk ceiling", <RiskBadge key="r" level={a.risk_ceiling} />],
        ["May delegate to", a.collaboration.may_delegate_to.join(", ") || "nobody"],
        ["May receive from", a.collaboration.may_receive_from.join(", ") || "any enabled agent that lists this one"],
        ["Max delegation depth", a.collaboration.max_delegation_depth],
        ["Review on conflict", a.collaboration.requires_review_on_conflict ? "required" : "not required"],
        ["Identity", <span key="i" className="font-mono text-xs break-all">{a.identity_id}</span>],
        ["Updated", when(a.updated_at)],
      ]} />
    </div>
  );
}

function ConfigureForm({ a, onSaved }: { a: AgentOut; onSaved: () => void }) {
  const { toast } = useToast();
  const [f, setF] = useState(() => ({ name: a.name, role: a.role, description: a.description, scopes: a.scopes, tools: a.tool_allowlist.join(", "), cfg: a.config, rules: a.collaboration, risk: a.risk_ceiling, note: "" }));
  const [busy, setBusy] = useState(false);
  const others = usePolling((s) => agentsApi.list({}, s), { deps: ["agent-keys"] });
  const keys = (others.data?.items ?? []).filter((x) => x.key !== a.key && x.status !== "retired").map((x) => [x.key, ""] as const);
  const errs = validateDraft({ key: a.key, name: f.name, config: f.cfg });
  const num = (k: keyof typeof f.cfg, v: string) => setF((p) => ({ ...p, cfg: { ...p.cfg, [k]: Number(v) } }));

  async function save() {
    setBusy(true);
    const body: AgentUpdate = { name: f.name, role: f.role, description: f.description, scopes: f.scopes, tool_allowlist: splitList(f.tools), config: f.cfg, collaboration: f.rules, risk_ceiling: f.risk, change_note: f.note || undefined };
    try { await agentsApi.update(a.id, body); toast("Saved as a new immutable version.", "ok"); onSaved(); } catch (e) { toast(toErr(e).message, "error"); } finally { setBusy(false); }
  }
  return (
    <form className="space-y-4" onSubmit={(e) => { e.preventDefault(); void save(); }}>
      <div className="grid gap-3 sm:grid-cols-2">
        <Field label="Name" error={errs.name}>{(p) => <Input {...p} value={f.name} maxLength={100} onChange={(e) => setF({ ...f, name: e.target.value })} />}</Field>
        <Field label="Role">{(p) => <Input {...p} value={f.role} maxLength={200} onChange={(e) => setF({ ...f, role: e.target.value })} />}</Field>
      </div>
      <Field label="Description">{(p) => <Textarea {...p} value={f.description} maxLength={1000} onChange={(e) => setF({ ...f, description: e.target.value })} />}</Field>
      <Field label="System prompt" hint="Untrusted content is never added to this; it only shapes the agent's task framing.">{(p) => <Textarea {...p} value={f.cfg.system_prompt} maxLength={8000} onChange={(e) => setF({ ...f, cfg: { ...f.cfg, system_prompt: e.target.value } })} />}</Field>
      <CheckList legend="Scopes" items={SCOPES} selected={f.scopes} onToggle={(v) => setF((p) => ({ ...p, scopes: toggle(p.scopes, v) }))} />
      <Field label="Tool allowlist" hint="Comma-separated tool names. Unknown tools are rejected by the server.">{(p) => <Input {...p} value={f.tools} onChange={(e) => setF({ ...f, tools: e.target.value })} />}</Field>
      <fieldset className="grid gap-3 sm:grid-cols-3"><legend className="mb-1.5 text-xs font-medium text-muted">Limits</legend>
        <Field label="Temperature (0-2)">{(p) => <Input {...p} type="number" step="0.1" value={f.cfg.temperature} onChange={(e) => num("temperature", e.target.value)} />}</Field>
        <Field label="Max tokens">{(p) => <Input {...p} type="number" value={f.cfg.max_tokens} onChange={(e) => num("max_tokens", e.target.value)} />}</Field>
        <Field label="Max steps">{(p) => <Input {...p} type="number" value={f.cfg.max_steps} onChange={(e) => num("max_steps", e.target.value)} />}</Field>
        <Field label="Max tool calls">{(p) => <Input {...p} type="number" value={f.cfg.max_tool_calls} onChange={(e) => num("max_tool_calls", e.target.value)} />}</Field>
        <Field label="Timeout (seconds)">{(p) => <Input {...p} type="number" value={f.cfg.timeout_seconds} onChange={(e) => num("timeout_seconds", e.target.value)} />}</Field>
        <Select label="Risk ceiling" value={f.risk} onChange={(v) => setF({ ...f, risk: v as typeof f.risk })} options={[["low", "low"], ["medium", "medium"], ["high", "high"], ["critical", "critical"]]} />
      </fieldset>
      {errs.config && <p role="alert" className="text-xs text-danger">{errs.config}</p>}
      <CheckList legend="Collaboration: may delegate to" items={keys} selected={f.rules.may_delegate_to} onToggle={(v) => setF((p) => ({ ...p, rules: { ...p.rules, may_delegate_to: toggle(p.rules.may_delegate_to, v) } }))} />
      <div className="grid gap-3 sm:grid-cols-2">
        <Field label="Max delegation depth (0-8)">{(p) => <Input {...p} type="number" min={0} max={8} value={f.rules.max_delegation_depth} onChange={(e) => setF({ ...f, rules: { ...f.rules, max_delegation_depth: Number(e.target.value) } })} />}</Field>
        <label className="flex items-center gap-2 self-end pb-2 text-sm"><input type="checkbox" className="size-4 accent-accent" checked={f.rules.requires_review_on_conflict} onChange={(e) => setF({ ...f, rules: { ...f.rules, requires_review_on_conflict: e.target.checked } })} />Human review on conflict</label>
      </div>
      <Field label="Change note (optional)">{(p) => <Input {...p} value={f.note} maxLength={500} onChange={(e) => setF({ ...f, note: e.target.value })} />}</Field>
      <div className="flex justify-end"><Button type="submit" variant="primary" loading={busy} disabled={!!errs.name || !!errs.config}>Save new version</Button></div>
    </form>
  );
}

function Performance({ k }: { k: string }) {
  const q = usePolling((s) => agentsApi.stats({}, s), { deps: ["stats", k] });
  if (q.loading && !q.data) return <LoadingState label="Loading performance" />;
  if (q.error && !q.data) return <ErrBox error={q.error} onRetry={q.refetch} />;
  const s = q.data?.items.find((x) => x.agent_key === k);
  if (!s || s.runs === 0) return <p className="text-sm text-muted">No recorded executions for this agent in the last period. Metrics appear only from real runs.{q.data?.notes.map((n) => <span key={n} className="block">{n}</span>)}</p>;
  return (
    <div className="space-y-2">
      <Dl rows={[["Runs", `${s.runs} (${s.successes} ok, ${s.failures} failed)`], ["Reliability", fmt.pct(s.reliability)], ["Accuracy", s.accuracy == null ? "no graded evaluations" : `${fmt.pct(s.accuracy)} (n=${s.accuracy_n})`], ["Avg latency", fmt.ms(s.avg_latency_ms)], ["p95 latency", fmt.ms(s.p95_latency_ms)], ["Cost", fmt.usd(s.cost_usd)], ["Tokens", fmt.num(s.total_tokens)], ["Tool calls", s.tool_calls], ["Delegations / conflicts", `${s.delegations} / ${s.conflicts}`], ["Collaboration quality", fmt.pct(s.collaboration_quality)]]} />
      {s.simulated_runs > 0 && <p className="text-xs text-warm">{s.simulated_runs} run(s) used the deterministic local fallback model and are excluded from accuracy claims.</p>}
    </div>
  );
}

function Versions({ id, version }: { id: string; version: number }) {
  const q = usePolling((s) => agentsApi.versions(id, s), { deps: ["versions", id, version] });
  if (q.loading && !q.data) return <LoadingState label="Loading versions" />;
  if (!q.data) return <ErrBox error={q.error} onRetry={q.refetch} />;
  return (
    <ol className="space-y-1.5 text-sm" aria-label="Version history">
      {[...q.data].sort((x, y) => y.version - x.version).map((v) => (
        <li key={v.version} className="rounded-lg border border-line px-3 py-2"><span className="font-medium">Version {v.version}</span> <span className="text-xs text-muted">{when(v.created_at)}</span>{v.change_note && <p className="text-xs text-muted">{v.change_note}</p>}</li>
      ))}
    </ol>
  );
}
