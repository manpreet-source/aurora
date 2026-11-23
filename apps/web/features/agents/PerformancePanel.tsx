"use client";
import { useState } from "react";
import { Button } from "@/components/ui/Button";
import { Card, CardHeader } from "@/components/ui/Card";
import { EmptyState } from "@/components/ui/EmptyState";
import { LoadingState } from "@/components/ui/Skeleton";
import { Table, TBody, Td, Th, THead, Tr } from "@/components/ui/Table";
import { useToast } from "@/components/ui/Toast";
import { usePolling } from "@/lib/api/hooks/use-polling";
import { agentsApi, toErr } from "./api";
import { fmt, toggle } from "./logic";
import { CheckList, ErrBox, Select } from "./shared";
import type { CompareOut } from "./types";

const DAY = 86_400_000;

export function PerformancePanel() {
  const { toast } = useToast();
  const [days, setDays] = useState("30");
  const [picked, setPicked] = useState<string[]>([]);
  const [cmp, setCmp] = useState<CompareOut | null>(null);
  const [busy, setBusy] = useState(false);
  const range = () => ({ since: new Date(Date.now() - Number(days) * DAY).toISOString() });
  const q = usePolling((s) => agentsApi.stats(range(), s), { deps: ["stats-all", days] });
  const items = q.data?.items ?? [];

  async function compare() {
    setBusy(true);
    try { setCmp(await agentsApi.compare({ agent_keys: picked, ...range() })); } catch (e) { toast(toErr(e).message, "error"); } finally { setBusy(false); }
  }
  return (
    <div className="space-y-4">
      <Card>
        <CardHeader title="Agent performance" description="Computed from real recorded executions only. Missing data is shown as no data, never zero." actions={<Select label="Period" value={days} onChange={(v) => { setDays(v); setCmp(null); }} options={[["7", "Last 7 days"], ["30", "Last 30 days"], ["90", "Last 90 days"]]} />} />
        {q.loading && !q.data ? <LoadingState label="Loading performance" lines={4} /> : !q.data ? <ErrBox error={q.error} onRetry={q.refetch} /> : items.length === 0 ? <EmptyState title="No agent executions in this period" description={q.data.notes.join(" ") || "Run an agent to produce metrics."} /> : (
          <>
            <Table caption="Per-agent metrics">
              <THead><Tr><Th>Agent</Th><Th>Runs</Th><Th>Reliability</Th><Th>Accuracy</Th><Th>Avg latency</Th><Th>p95</Th><Th>Cost</Th><Th>Tools</Th><Th>Collab.</Th><Th>Simulated</Th></Tr></THead>
              <TBody>{items.map((s) => (
                <Tr key={s.agent_key}><Td className="font-mono text-xs">{s.agent_key}</Td><Td>{s.runs}</Td><Td>{fmt.pct(s.reliability)}</Td><Td>{s.accuracy == null ? "no data" : `${fmt.pct(s.accuracy)} (n=${s.accuracy_n})`}</Td><Td>{fmt.ms(s.avg_latency_ms)}</Td><Td>{fmt.ms(s.p95_latency_ms)}</Td><Td>{fmt.usd(s.cost_usd)}</Td><Td>{s.tool_calls}</Td><Td>{fmt.pct(s.collaboration_quality)}</Td><Td>{s.simulated_runs}</Td></Tr>
              ))}</TBody>
            </Table>
            {q.data.notes.length > 0 && <ul className="mt-2 text-xs text-muted">{q.data.notes.map((n) => <li key={n}>{n}</li>)}</ul>}
          </>
        )}
      </Card>
      <Card>
        <CardHeader title="Compare agents" description="Pick 2 to 12 agents. The best value is marked only when at least two agents have data." />
        {items.length < 2 ? <p className="text-sm text-muted">At least two agents with recorded executions are needed to compare.</p> : (
          <div className="space-y-3">
            <CheckList legend="Agents" items={items.map((s) => [s.agent_key, `${s.runs} runs`] as const)} selected={picked} onToggle={(v) => { setPicked((p) => toggle(p, v)); setCmp(null); }} />
            <Button variant="primary" loading={busy} disabled={picked.length < 2 || picked.length > 12} onClick={compare}>Compare {picked.length} agents</Button>
            {cmp && (
              <>
                <Table caption="Agent comparison">
                  <THead><Tr><Th>Metric</Th>{picked.map((k) => <Th key={k} className="font-mono normal-case">{k}</Th>)}<Th>Best</Th></Tr></THead>
                  <TBody>{cmp.rows.map((r) => <Tr key={r.metric}><Td>{r.metric}</Td>{picked.map((k) => <Td key={k}>{r.values[k] == null ? "no data" : r.values[k]}</Td>)}<Td className="font-mono text-xs">{r.best ?? "-"}</Td></Tr>)}</TBody>
                </Table>
                {cmp.notes.length > 0 && <ul className="text-xs text-muted">{cmp.notes.map((n) => <li key={n}>{n}</li>)}</ul>}
              </>
            )}
          </div>
        )}
      </Card>
    </div>
  );
}
