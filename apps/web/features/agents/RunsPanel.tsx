"use client";
import { useState } from "react";
import { SimulatedBadge } from "@/components/shell/SimulatedBadge";
import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { Card, CardHeader } from "@/components/ui/Card";
import { EmptyState } from "@/components/ui/EmptyState";
import { Field, Input } from "@/components/ui/Input";
import { LoadingState } from "@/components/ui/Skeleton";
import { useToast } from "@/components/ui/Toast";
import { useCursorList } from "@/lib/api/hooks/use-cursor-list";
import { usePolling } from "@/lib/api/hooks/use-polling";
import { agentsApi, toErr } from "./api";
import { DelegationGraph } from "./DelegationGraph";
import { isActiveStatus } from "./logic";
import { Dl, ErrBox, Select, StatusBadge, when } from "./shared";
import type { AgentRunOut, ConflictOut } from "./types";

export function RunsPanel({ selected, onSelect }: { selected: string | null; onSelect: (id: string | null) => void }) {
  const [status, setStatus] = useState("");
  const [agent, setAgent] = useState("");
  const list = useCursorList((cursor, s) => agentsApi.runs({ cursor, status: status || undefined, agent: agent || undefined }, s), (r) => r.id, [status, agent]);
  return (
    <div className="grid gap-4 lg:grid-cols-[minmax(0,2fr)_minmax(0,3fr)]">
      <Card className="min-w-0">
        <CardHeader title="Execution history" description="Every agent run recorded by the server, newest first." />
        <div className="mb-3 flex flex-wrap items-end gap-2">
          <Select label="Status" value={status} onChange={setStatus} options={[["", "All"], ["pending", "pending"], ["running", "running"], ["waiting_approval", "waiting approval"], ["succeeded", "succeeded"], ["failed", "failed"], ["cancelled", "cancelled"], ["limit_exceeded", "limit exceeded"]]} />
          <label className="flex min-w-32 flex-1 flex-col gap-1 text-xs font-medium text-muted">Entry agent key<Input value={agent} onChange={(e) => setAgent(e.target.value.trim())} placeholder="e.g. supervisor" /></label>
        </div>
        {list.loading ? <LoadingState label="Loading runs" lines={4} /> : list.error ? <ErrBox error={list.error} onRetry={list.reload} /> : list.items.length === 0 ? <EmptyState title="No runs" description="Runs appear here after you assign a task to an agent." /> : (
          <ul className="space-y-1.5" aria-label="Agent runs">
            {list.items.map((r) => (
              <li key={r.id}><button type="button" aria-current={selected === r.id ? "true" : undefined} onClick={() => onSelect(r.id)} className={`w-full rounded-lg border px-3 py-2 text-left hover:bg-white/5 ${selected === r.id ? "border-accent/60 bg-accent/5" : "border-line"}`}>
                <span className="line-clamp-2 text-sm">{r.goal}</span>
                <span className="mt-1 flex flex-wrap items-center gap-2 text-xs text-muted"><StatusBadge s={r.status} /><span className="font-mono">{r.entry_agent}</span><span>{when(r.created_at)}</span>{r.simulated && <SimulatedBadge />}</span>
              </button></li>
            ))}
          </ul>
        )}
        {list.hasMore && <div className="mt-3 flex justify-center"><Button size="sm" onClick={list.loadMore} loading={list.loadingMore}>Load more</Button></div>}
      </Card>
      <div className="min-w-0">{selected ? <RunDetail key={selected} id={selected} onChanged={list.reload} /> : <EmptyState title="Select a run" description="See its limits, messages, delegation graph and conflicts." />}</div>
    </div>
  );
}

function RunDetail({ id, onChanged }: { id: string; onChanged: () => void }) {
  const { toast } = useToast();
  const run = usePolling<AgentRunOut>((s) => agentsApi.run(id, s), { deps: ["run", id], intervalMs: 3000, stopWhen: (r) => !isActiveStatus(r.status) });
  const r = run.data;
  const finished = r ? !isActiveStatus(r.status) : false;
  async function cancel() {
    try { await agentsApi.cancelRun(id); toast("Cancellation requested.", "ok"); await run.refetch(); onChanged(); } catch (e) { toast(toErr(e).message, "error"); }
  }
  if (!r) return run.error ? <ErrBox error={run.error} onRetry={run.refetch} /> : <Card><LoadingState label="Loading run" lines={5} /></Card>;
  return (
    <Card className="min-w-0 space-y-5">
      <header className="flex flex-wrap items-start justify-between gap-2">
        <div className="min-w-0"><h2 className="text-sm font-semibold break-words">{r.goal}</h2><p className="mt-1 flex flex-wrap items-center gap-2 text-xs text-muted"><StatusBadge s={r.status} />{r.simulated && <SimulatedBadge />}<span className="font-mono">{r.id}</span></p></div>
        {!finished && <Button size="sm" variant="danger" onClick={cancel}>Cancel run</Button>}
      </header>
      {r.simulated && <p className="text-xs text-warm">This run used the deterministic local fallback or a test stub, not a language model. Its outputs are not model reasoning.</p>}
      {r.error && <p role="alert" className="text-sm text-danger">{r.error}</p>}
      <Dl rows={[
        ["Entry agent", <span key="e" className="font-mono">{r.entry_agent}</span>],
        ["Steps", `${r.counters.steps} / ${r.limits.max_steps}`],
        ["Tool calls", `${r.counters.tool_calls} / ${r.limits.max_tool_calls}`],
        ["Messages", `${r.counters.messages} / ${r.limits.max_messages}`],
        ["Depth seen", `${r.counters.max_depth_seen} / ${r.limits.max_depth}`],
        ["Failures", r.counters.failures],
        ["Started", when(r.created_at)], ["Finished", when(r.finished_at)],
      ]} />
      {r.result && <details><summary className="cursor-pointer text-xs text-muted">Result</summary><pre className="mt-1 max-h-72 overflow-auto rounded bg-white/4 p-2 text-xs">{JSON.stringify(r.result, null, 2)}</pre></details>}
      <GraphSection id={id} entry={r.entry_agent} refreshKey={r.status + r.counters.messages} />
      <ConflictsSection id={id} refreshKey={r.status} />
      <MessagesSection id={id} refreshKey={r.counters.messages} />
    </Card>
  );
}

function GraphSection({ id, entry, refreshKey }: { id: string; entry: string; refreshKey: string }) {
  const g = usePolling((s) => agentsApi.graph(id, s), { deps: ["graph", id, refreshKey] });
  return (
    <section aria-labelledby={`g-${id}`}><h3 id={`g-${id}`} className="mb-2 text-xs font-medium text-muted">Delegation graph</h3>
      {g.loading && !g.data ? <LoadingState label="Loading graph" lines={2} /> : g.data ? <DelegationGraph graph={g.data} entry={entry} /> : <ErrBox error={g.error} onRetry={g.refetch} />}
    </section>
  );
}

function ConflictsSection({ id, refreshKey }: { id: string; refreshKey: string }) {
  const c = usePolling((s) => agentsApi.conflicts(id, s), { deps: ["conflicts", id, refreshKey] });
  if (c.loading && !c.data) return null;
  if (!c.data) return <ErrBox error={c.error} onRetry={c.refetch} />;
  if (c.data.length === 0) return <section><h3 className="mb-1 text-xs font-medium text-muted">Conflicts</h3><p className="text-sm text-muted">No conflicting outputs in this run.</p></section>;
  return (
    <section aria-labelledby={`c-${id}`}><h3 id={`c-${id}`} className="mb-2 text-xs font-medium text-muted">Conflicts (human review)</h3>
      <ul className="space-y-2">{c.data.map((x) => <ConflictRow key={x.id} c={x} onDone={c.refetch} />)}</ul>
    </section>
  );
}

function ConflictRow({ c, onDone }: { c: ConflictOut; onDone: () => void }) {
  const { toast } = useToast();
  const [res, setRes] = useState("");
  const [chosen, setChosen] = useState("");
  const [busy, setBusy] = useState(false);
  async function resolve() {
    setBusy(true);
    try { await agentsApi.resolveConflict(c.id, { resolution: res, chosen_agent: chosen || null }); toast("Conflict resolved.", "ok"); onDone(); } catch (e) { toast(toErr(e).message, "error"); } finally { setBusy(false); }
  }
  return (
    <li className="rounded-lg border border-line p-3 text-sm">
      <p className="flex flex-wrap items-center gap-2 font-medium">{c.topic} <StatusBadge s={c.status} /></p>
      <ul className="mt-1 space-y-0.5 text-xs text-muted">{c.outputs.map((o, i) => <li key={i}><span className="font-mono">{o.agent}</span>: {o.summary ?? "(no summary)"}</li>)}</ul>
      {c.resolution && <p className="mt-1 text-xs">Resolution: {c.resolution}</p>}
      {c.status !== "resolved" && (
        <form className="mt-2 grid gap-2 sm:grid-cols-[1fr_auto_auto] sm:items-end" onSubmit={(e) => { e.preventDefault(); void resolve(); }}>
          <Field label="Resolution">{(p) => <Input {...p} value={res} maxLength={2000} onChange={(e) => setRes(e.target.value)} />}</Field>
          <Select label="Chosen agent" value={chosen} onChange={setChosen} options={[["", "none"], ...c.agents.map((a) => [a, a] as const)]} />
          <Button type="submit" size="sm" loading={busy} disabled={!res.trim()}>Resolve</Button>
        </form>
      )}
    </li>
  );
}

function MessagesSection({ id, refreshKey }: { id: string; refreshKey: number }) {
  const m = useCursorList((cursor, s) => agentsApi.messages(id, { cursor }, s), (x) => x.id, [id, refreshKey]);
  return (
    <section aria-labelledby={`m-${id}`}><h3 id={`m-${id}`} className="mb-1 text-xs font-medium text-muted">Messages (untrusted data, oldest first)</h3>
      {m.loading ? <LoadingState label="Loading messages" lines={2} /> : m.error ? <ErrBox error={m.error} onRetry={m.reload} /> : m.items.length === 0 ? <p className="text-sm text-muted">No messages recorded.</p> : (
        <ol className="space-y-2">{m.items.map((x) => (
          <li key={x.id} className="rounded-lg border border-line p-2.5 text-sm">
            <p className="flex flex-wrap items-center gap-2 text-xs text-muted"><Badge>{x.type}</Badge><span className="font-mono">{x.sender} to {x.recipient}</span><span>depth {x.depth}</span>{x.scan_verdict && x.scan_verdict !== "clean" && <Badge tone={x.scan_verdict === "blocked" ? "danger" : "warm"}>scan: {x.scan_verdict}</Badge>}</p>
            <p className="mt-1 whitespace-pre-wrap break-words">{x.content}</p>
          </li>))}
        </ol>
      )}
      {m.hasMore && <div className="mt-2 flex justify-center"><Button size="sm" onClick={m.loadMore} loading={m.loadingMore}>Load more</Button></div>}
    </section>
  );
}
