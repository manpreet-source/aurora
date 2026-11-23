"use client";
import { useState } from "react";
import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { Card, CardHeader } from "@/components/ui/Card";
import { EmptyState } from "@/components/ui/EmptyState";
import { Field, Input } from "@/components/ui/Input";
import { Table, TBody, Td, Th, THead, Tr } from "@/components/ui/Table";
import { useToast } from "@/components/ui/Toast";
import { formatDateTime, formatPercent } from "@/lib/format";
import { selfApi, toErr, useLoad, usePaged } from "./api";
import { ErrBox, LoadingState, LoadMore, label, mono, Select, SimBadge } from "./shared";

const SOURCES = [["", "All sources"], ["failed_task", "Failed task"], ["tool_failure", "Tool failure"], ["low_eval_score", "Low eval score"], ["agent_failure", "Agent failure"], ["human_feedback", "Human feedback"]] as const;

export function BaselinePanel() {
  const b = useLoad((s) => selfApi.baselines(s), "baselines");
  return (
    <Card>
      <CardHeader title="Evaluation baselines" description="Pinned benchmark runs that candidates are compared against. Scores come from executed items only." />
      {b.loading && !b.data ? <LoadingState label="Loading baselines" /> : b.error && !b.data ? <ErrBox error={b.error} onRetry={b.reload} /> :
        !b.data || b.data.length === 0 ? (
          <EmptyState title="No baseline pinned" description="Run a benchmark on the Learning page and pin the run as a baseline. Proposals cannot be benchmarked without one." />
        ) : (
          <div className="space-y-4">
            {b.data.map((x) => (
              <section key={x.id} aria-label={`Baseline ${x.label}`}>
                <div className="mb-1.5 flex flex-wrap items-center gap-2">
                  <h3 className="text-sm font-medium">{x.label}</h3>
                  {x.simulated && <SimBadge />}
                  <span className="text-xs text-muted">pinned {formatDateTime(x.created_at)}</span>
                </div>
                <Table caption={`Suite scores for baseline ${x.label}`}>
                  <THead><Tr><Th>Suite</Th><Th>Score</Th><Th>Passed</Th><Th>Failed</Th><Th>Errors</Th><Th>Executed / total</Th></Tr></THead>
                  <TBody>
                    {x.scores.map((s) => (
                      <Tr key={s.suite_key}>
                        <Td><span className="font-mono text-xs">{s.suite_key}</span> <span className="text-xs text-muted">v{s.version}</span></Td>
                        <Td className="tabular-nums">{s.score === null ? <span className="text-muted">not executed</span> : formatPercent(s.score, 1)}</Td>
                        <Td className="tabular-nums">{s.passed}</Td><Td className="tabular-nums">{s.failed}</Td><Td className="tabular-nums">{s.errors}</Td>
                        <Td className="tabular-nums">{s.executed} / {s.total}</Td>
                      </Tr>
                    ))}
                  </TBody>
                </Table>
              </section>
            ))}
          </div>
        )}
    </Card>
  );
}

export function WeaknessPanel({ canScan }: { canScan: boolean }) {
  const [source, setSource] = useState("");
  const [hours, setHours] = useState("168");
  const [minScore, setMinScore] = useState("0.6");
  const [busy, setBusy] = useState(false);
  const p = usePaged((c, s) => selfApi.observations({ cursor: c, source: source || undefined }, s), `obs:${source}`);
  const { toast } = useToast();
  const hoursN = Number(hours);
  const scoreN = Number(minScore);
  const valid = Number.isInteger(hoursN) && hoursN >= 1 && hoursN <= 2160 && scoreN >= 0 && scoreN <= 1;

  async function scan() {
    setBusy(true);
    try {
      const r = await selfApi.scan({ since_hours: hoursN, min_eval_score: scoreN });
      toast(`Scan finished: ${r.created} new, ${r.skipped_existing} already known.`, "ok");
      p.reload();
    } catch (e) { toast(toErr(e).message, "error"); } finally { setBusy(false); }
  }

  const counts = p.items.reduce<Record<string, number>>((m, o) => ({ ...m, [o.source]: (m[o.source] ?? 0) + 1 }), {});
  return (
    <Card>
      <CardHeader
        title="Observed weaknesses"
        description="Derived only from real failed tasks, tool failures, low evaluation scores and agent failures. Nothing is invented; an empty list means nothing has failed in the scanned window."
        actions={<Select label="Source" value={source} onChange={setSource} options={SOURCES} />}
      />
      {canScan && (
        <form className="mb-4 flex flex-wrap items-end gap-3" onSubmit={(e) => { e.preventDefault(); if (valid) void scan(); }}>
          <div className="w-32"><Field label="Window (hours)" error={Number.isInteger(hoursN) && hoursN >= 1 && hoursN <= 2160 ? null : "1 to 2160"}>{(f) => <Input {...f} inputMode="numeric" value={hours} onChange={(e) => setHours(e.target.value)} />}</Field></div>
          <div className="w-36"><Field label="Min eval score (0-1)" error={scoreN >= 0 && scoreN <= 1 ? null : "0 to 1"}>{(f) => <Input {...f} inputMode="decimal" value={minScore} onChange={(e) => setMinScore(e.target.value)} />}</Field></div>
          <Button type="submit" variant="primary" loading={busy} disabled={!valid}>Scan real records</Button>
        </form>
      )}
      {Object.keys(counts).length > 0 && (
        <p className="mb-3 flex flex-wrap gap-2 text-xs text-muted" aria-label="Loaded observations by source">
          {Object.entries(counts).map(([k, v]) => <Badge key={k}>{label(k)}: {v}</Badge>)}
          {p.hasMore && <span>(loaded so far)</span>}
        </p>
      )}
      {p.loading && p.items.length === 0 ? <LoadingState label="Loading observations" /> : p.error && p.items.length === 0 ? <ErrBox error={p.error} onRetry={p.reload} /> :
        p.items.length === 0 ? <EmptyState title="No weaknesses observed" description={canScan ? "Run a scan to collect observations from real task, tool and evaluation records." : "No observations have been recorded yet."} /> : (
        <>
          <Table caption="Observations">
            <THead><Tr><Th>Summary</Th><Th>Source</Th><Th>Severity</Th><Th>Evidence record</Th><Th>Proposal</Th><Th>Seen</Th></Tr></THead>
            <TBody>
              {p.items.map((o) => (
                <Tr key={o.id}>
                  <Td className="max-w-md">{o.summary}</Td>
                  <Td>{label(o.source)}</Td>
                  <Td><Badge tone={o.severity === "high" ? "danger" : o.severity === "medium" ? "warm" : "neutral"}>{o.severity}</Badge></Td>
                  <Td><span className="text-xs text-muted">{o.ref_module}</span><div className={mono}>{o.ref_id}</div></Td>
                  <Td>{o.proposal_id ? <span className="text-xs text-ok">linked</span> : <span className="text-xs text-muted">none yet</span>}</Td>
                  <Td className="whitespace-nowrap text-xs text-muted">{formatDateTime(o.created_at)}</Td>
                </Tr>
              ))}
            </TBody>
          </Table>
          <LoadMore p={p} />
        </>
      )}
    </Card>
  );
}
