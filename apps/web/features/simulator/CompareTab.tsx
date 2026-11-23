"use client";
import { useEffect, useState } from "react";
import { Badge, Card, CardHeader, EmptyState, ErrorState, Skeleton, Table, TBody, Td, Th, THead, Tr } from "@/components/ui";
import { simApi } from "./api";
import { BarChart } from "./charts";
import type { CompareRunsOut } from "./types";
import { useLoad } from "./use-load";
import { fmt } from "./util";

export function CompareTab({ runIds }: { runIds: string[] }) {
  const ok = runIds.length >= 2 && runIds.length <= 10;
  const cmp = useLoad<CompareRunsOut | null>((s) => (ok ? simApi.compare(runIds) : Promise.resolve(null)), [runIds.join(",")]);
  const [key, setKey] = useState("");
  const rows = cmp.data?.rows ?? [];
  useEffect(() => { if (rows.length && !rows.some((r) => r.key === key)) setKey(rows[0]!.key); }, [rows, key]);

  if (!ok) return <EmptyState title="Select 2 to 10 runs to compare" description="Tick runs in the History tab, then choose Compare." />;
  if (cmp.error) return <ErrorState title="Comparison failed" message={cmp.error.message} requestId={cmp.error.requestId} onRetry={cmp.reload} />;
  if (!cmp.data) return <Skeleton className="h-48 w-full" />;
  const c = cmp.data;
  const short = (id: string) => id.slice(0, 8);
  const row = rows.find((r) => r.key === key);
  return (
    <div className="space-y-4">
      <Card>
        <CardHeader title="Run comparison" description="Summary values side by side. n/a means the run has no numeric value for that key; it is never treated as zero."
          actions={<Badge tone={c.same_scenario ? "ok" : "warm"}>{c.same_scenario ? "same scenario" : "different scenarios"}</Badge>} />
        {c.notes.length > 0 && <ul className="mb-3 list-disc space-y-1 pl-5 text-sm text-muted">{c.notes.map((n) => <li key={n}>{n}</li>)}</ul>}
        {!rows.length ? <EmptyState title="No common numeric keys to compare" /> : (
          <div className="overflow-x-auto">
            <Table caption="Comparison of run summary values">
              <THead><Tr><Th>Key</Th>{c.run_ids.map((id) => <Th key={id}><span className="font-mono">{short(id)}</span></Th>)}<Th>Spread</Th></Tr></THead>
              <TBody>
                {rows.map((r) => (
                  <Tr key={r.key}>
                    <Td className="font-mono">{r.key}</Td>
                    {c.run_ids.map((id) => <Td key={id} className="font-mono">{fmt(r.values[id] ?? null)}</Td>)}
                    <Td className="font-mono">{fmt(r.spread ?? null)}</Td>
                  </Tr>
                ))}
              </TBody>
            </Table>
          </div>
        )}
      </Card>
      {rows.length > 0 && row && (
        <Card>
          <CardHeader title="Chart" description="Pick a summary key to compare visually." />
          <label className="mb-3 block text-xs font-medium text-muted">Key
            <select value={key} onChange={(e) => setKey(e.target.value)} className="mt-1.5 block h-9 rounded-lg border border-line-strong bg-bg-2 px-2 text-sm text-text">
              {rows.map((r) => <option key={r.key} value={r.key}>{r.key}</option>)}
            </select>
          </label>
          <BarChart title={`Comparison of ${row.key}`} bars={c.run_ids.map((id) => ({ label: short(id), value: row.values[id] ?? null }))} />
        </Card>
      )}
    </div>
  );
}
