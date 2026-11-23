"use client";
import { Table, TBody, Td, Th, THead, Tr } from "@/components/ui/Table";
import { layoutGraph } from "./logic";
import { StatusBadge } from "./shared";
import type { DelegationGraphOut } from "./types";

const stroke = (s: string) => (s.startsWith("rejected") || s === "failed" ? "var(--color-danger)" : s === "completed" ? "var(--color-ok)" : "var(--color-accent)");

/** SVG view of a real delegation graph plus an equivalent table, so the information is not visual-only. */
export function DelegationGraph({ graph, entry }: { graph: DelegationGraphOut; entry?: string }) {
  if (graph.nodes.length === 0 && graph.edges.length === 0) return <p className="text-sm text-muted">This run recorded no delegations.</p>;
  const L = layoutGraph(graph.nodes, graph.edges, entry);
    return (
    <div className="space-y-3">
      <div className="overflow-x-auto rounded-lg border border-line">
        <svg role="img" aria-label={`Delegation graph with ${L.nodes.length} agents and ${L.edges.length} delegations; details in the table below.`} viewBox={`0 0 ${L.width} ${L.height}`} width={L.width} height={L.height} className="mx-auto block max-w-none">
          <defs><marker id="arr" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse"><path d="M0 0L10 5L0 10z" fill="currentColor" className="text-muted" /></marker></defs>
          {L.edges.map((e) => (
            <line key={e.id} x1={e.x1} y1={e.y1 + 14} x2={e.x2} y2={e.y2 - 14} stroke={stroke(e.status)} strokeWidth={1.5} strokeDasharray={e.status.startsWith("rejected") ? "4 3" : undefined} markerEnd="url(#arr)" />
          ))}
          {L.nodes.map((n) => (
            <g key={n.id} transform={`translate(${n.x},${n.y})`}>
              <rect x={-52} y={-14} width={104} height={28} rx={8} fill="var(--color-bg-2)" stroke="var(--color-line-strong)" />
              <text textAnchor="middle" dy="4" fontSize="11" fill="var(--color-text)" fontFamily="var(--font-mono, monospace)">{n.id.length > 14 ? `${n.id.slice(0, 13)}…` : n.id}</text>
            </g>
          ))}
        </svg>
      </div>
      {graph.cycles_rejected > 0 && <p className="text-sm text-warm">{graph.cycles_rejected} delegation(s) were rejected because they would form a cycle.</p>}
      <Table caption="Delegations in this run">
        <THead><Tr><Th>From</Th><Th>To</Th><Th>Depth</Th><Th>Status</Th></Tr></THead>
        <TBody>{graph.edges.map((e) => <Tr key={e.id}><Td className="font-mono text-xs">{e.from_agent}</Td><Td className="font-mono text-xs">{e.to_agent}</Td><Td>{e.depth}</Td><Td><StatusBadge s={e.status} /></Td></Tr>)}</TBody>
      </Table>
    </div>
  );
}
