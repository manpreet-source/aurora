"use client";
import { useState } from "react";
import { Button } from "@/components/ui/Button";
import { Card, CardHeader } from "@/components/ui/Card";
import { EmptyState } from "@/components/ui/EmptyState";
import { LoadingState } from "@/components/ui/Skeleton";
import { Table, TBody, Td, Th, THead, Tr } from "@/components/ui/Table";
import { useToast } from "@/components/ui/Toast";
import { useCursorList } from "@/lib/api/hooks/use-cursor-list";
import { quantumApi, toErr } from "./api";
import { ResultView } from "./ResultView";
import { ErrBox, Select, StateBadge } from "./shared";
import type { QuantumJobOut } from "./types";

const STATES = [["", "All states"], ["queued", "Queued"], ["running", "Running"], ["succeeded", "Succeeded"], ["failed", "Failed"], ["cancelled", "Cancelled"]] as const;
const when = (s?: string | null) => (s ? new Date(s).toLocaleString() : "n/a");

export function JobsPanel({ refreshKey }: { refreshKey: number }) {
  const { toast } = useToast();
  const [state, setState] = useState("");
  const [sel, setSel] = useState<string | null>(null);
  const list = useCursorList((cur, s) => quantumApi.jobs({ state: state || undefined, cursor: cur }, s), (j) => j.id, [state, refreshKey]);
  const selected: QuantumJobOut | undefined = list.items.find((j) => j.id === sel);

  async function cancel(id: string) {
    try { await quantumApi.cancel(id); toast("Job cancelled.", "ok"); await list.reload(); } catch (e) { toast(toErr(e).message, "error"); }
  }

  return (
    <div className="space-y-5">
      <Card>
        <CardHeader title="Job history" description="Every simulator job run in this workspace." actions={
          <div className="flex items-end gap-2">
            <Select label="State" value={state} onChange={setState} options={STATES} />
            <Button onClick={() => void list.reload()}>Refresh</Button>
          </div>
        } />
        {list.loading ? <LoadingState label="Loading jobs" />
          : list.error ? <ErrBox error={list.error} onRetry={() => void list.reload()} />
          : list.items.length === 0 ? <EmptyState title={state ? "No jobs in this state" : "No jobs yet"} description="Run a simulation in the Laboratory tab and it will appear here." />
          : (
            <>
              <Table caption="Quantum jobs">
                <THead><Tr><Th>Submitted</Th><Th>State</Th><Th>Backend</Th><Th className="text-right">Shots</Th><Th className="text-right">Seed</Th><Th><span className="sr-only">Actions</span></Th></Tr></THead>
                <TBody>
                  {list.items.map((j) => (
                    <Tr key={j.id}>
                      <Td className="whitespace-nowrap">{when(j.created_at)}</Td>
                      <Td><StateBadge s={j.state} /></Td>
                      <Td className="font-mono text-xs">{j.backend}</Td>
                      <Td className="text-right tabular-nums">{j.shots}</Td>
                      <Td className="text-right tabular-nums">{j.seed}</Td>
                      <Td className="whitespace-nowrap text-right">
                        <Button size="sm" variant="ghost" aria-pressed={sel === j.id} onClick={() => setSel(sel === j.id ? null : j.id)} aria-label={`${sel === j.id ? "Hide" : "View"} job from ${when(j.created_at)}`}>{sel === j.id ? "Hide" : "View"}</Button>
                        {(j.state === "queued" || j.state === "running") && <Button size="sm" variant="danger" onClick={() => void cancel(j.id)} aria-label={`Cancel job from ${when(j.created_at)}`}>Cancel</Button>}
                      </Td>
                    </Tr>
                  ))}
                </TBody>
              </Table>
              {list.hasMore && <div className="mt-3"><Button loading={list.loadingMore} onClick={() => void list.loadMore()}>Load more</Button></div>}
            </>
          )}
      </Card>
      {selected && (
        <Card aria-live="polite">
          <CardHeader title="Job detail" actions={<StateBadge s={selected.state} />} />
          <p className="mb-3 font-mono text-xs text-muted">job {selected.id} - finished {when(selected.finished_at)}</p>
          {selected.error && <ErrBox title="Job error" error={new Error(selected.error)} />}
          {selected.result ? <ResultView result={selected.result} /> : !selected.error && <p className="text-sm text-muted">No result recorded for this job (state: {selected.state}).</p>}
        </Card>
      )}
    </div>
  );
}
