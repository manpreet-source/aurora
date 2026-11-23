"use client";
import { useState } from "react";
import { Badge, Button, EmptyState, ErrorState, Skeleton, Table, TBody, Td, Th, THead, Tr } from "@/components/ui";
import { simApi } from "./api";
import type { SimDomainOut, SimRunOut } from "./types";
import { usePages } from "./use-pages";
import { stateTone } from "./util";

const STATES = ["queued", "running", "succeeded", "failed", "cancelled"];

export function HistoryTab({
  domains, selected, onToggle, onOpen, onCompare, refreshKey,
}: {
  domains: SimDomainOut[];
  selected: string[];
  onToggle: (id: string) => void;
  onOpen: (id: string) => void;
  onCompare: () => void;
  refreshKey: number;
}) {
  const [domain, setDomain] = useState("");
  const [state, setState] = useState("");
  const list = usePages<SimRunOut>((c, s) => simApi.runs({ domain, state }, c, s), [domain, state, refreshKey]);
  const sel = "mt-1.5 block h-10 rounded-lg border border-line-strong bg-bg-2 px-3 text-sm text-text";
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-end gap-3">
        <label className="text-xs font-medium text-muted">Domain
          <select value={domain} onChange={(e) => setDomain(e.target.value)} className={sel}>
            <option value="">All domains</option>
            {domains.map((d) => <option key={d.name} value={d.name}>{d.name}</option>)}
          </select>
        </label>
        <label className="text-xs font-medium text-muted">State
          <select value={state} onChange={(e) => setState(e.target.value)} className={sel}>
            <option value="">Any state</option>
            {STATES.map((s) => <option key={s} value={s}>{s}</option>)}
          </select>
        </label>
        <Button variant="primary" onClick={onCompare} disabled={selected.length < 2}>Compare {selected.length} selected (2 to 10)</Button>
        {selected.length > 0 && <Button variant="ghost" onClick={() => selected.forEach(onToggle)}>Clear selection</Button>}
      </div>
      {list.error && <ErrorState title="Could not load run history" message={list.error.message} requestId={list.error.requestId} onRetry={list.reload} />}
      {list.loading && !list.items.length && !list.error && <Skeleton className="h-40 w-full" />}
      {!list.loading && !list.error && !list.items.length && <EmptyState title="No runs yet" description="Runs appear here after you run a scenario." />}
      {list.items.length > 0 && (
        <div className="overflow-x-auto">
          <Table caption="Simulation run history">
            <THead><Tr><Th>Compare</Th><Th>Domain</Th><Th>State</Th><Th>Seed</Th><Th>Created</Th><Th>Duration</Th><Th>Open</Th></Tr></THead>
            <TBody>
              {list.items.map((r) => {
                const checked = selected.includes(r.id);
                return (
                  <Tr key={r.id}>
                    <Td><input type="checkbox" checked={checked} disabled={!checked && selected.length >= 10} onChange={() => onToggle(r.id)} aria-label={`Select run ${r.id.slice(0, 8)} for comparison`} className="h-4 w-4 accent-[var(--color-accent)]" /></Td>
                    <Td className="font-mono">{r.domain}</Td>
                    <Td><Badge tone={stateTone(r.state)}>{r.state}</Badge></Td>
                    <Td className="font-mono">{r.seed}</Td>
                    <Td>{new Date(r.created_at).toLocaleString()}</Td>
                    <Td className="font-mono">{r.duration_ms === null ? "n/a" : `${Math.round(r.duration_ms)} ms`}</Td>
                    <Td><Button size="sm" variant="ghost" onClick={() => onOpen(r.id)} aria-label={`Open run ${r.id.slice(0, 8)}`}>Open</Button></Td>
                  </Tr>
                );
              })}
            </TBody>
          </Table>
        </div>
      )}
      {list.hasMore && <Button onClick={list.more} loading={list.loading}>Load more</Button>}
    </div>
  );
}
