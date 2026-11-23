"use client";

import { useMemo, useState, type KeyboardEvent } from "react";
import { Badge, Card, EmptyState, ErrorState, LoadingState, UnavailableNote } from "@/components/ui";
import { graphApi } from "./ext-api";
import type { EntityOut, GraphNode, NeighbourhoodOut } from "./ext-types";
import { forceLayout } from "./force";
import { availabilityTone, typeCounts } from "./util";
import { useLoad } from "./use-load";

const W = 900;
const H = 560;
const LIMITS = [50, 100, 200, 400];
const select = "h-10 rounded-lg border border-line-strong bg-bg-2 px-3 text-sm text-text";

/** Stable hue per entity type; the legend and node labels carry the same information so colour is never the only cue. */
function hue(type: string): number {
  let h = 0;
  for (let i = 0; i < type.length; i++) h = (h * 31 + type.charCodeAt(i)) % 360;
  return h;
}
const fill = (t: string) => `hsl(${hue(t)} 60% 55%)`;

export function GraphPanel() {
  const [type, setType] = useState("");
  const [limit, setLimit] = useState(100);
  const [sel, setSel] = useState<string | null>(null);
  const g = useLoad((s) => graphApi.exportGraph(limit, type, s), [limit, type]);
  const stats = useLoad((s) => graphApi.stats(s), []);
  const backends = useLoad((s) => graphApi.backends(s), []);

  const pos = useMemo(() => (g.data ? forceLayout(g.data.nodes, g.data.links, W, H) : null), [g.data]);
  const legend = useMemo(() => typeCounts(g.data?.nodes ?? []), [g.data]);
  const types = Object.keys(stats.data?.by_type ?? {}).sort();

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-2">
        <select aria-label="Entity type" className={select} value={type} onChange={(e) => { setType(e.target.value); setSel(null); }}>
          <option value="">All types</option>{types.map((t) => <option key={t} value={t}>{t}</option>)}
        </select>
        <select aria-label="Maximum nodes" className={select} value={limit} onChange={(e) => setLimit(Number(e.target.value))}>{LIMITS.map((l) => <option key={l} value={l}>up to {l} nodes</option>)}</select>
        <div className="ml-auto flex flex-wrap items-center gap-1.5 text-xs text-muted">
          {backends.data?.map((b) => <Badge key={b.name} tone={availabilityTone(b.availability)} title={b.detail}>{b.name}: {b.availability.replace("_", " ")}</Badge>)}
          {backends.error && <span>Backend status unavailable.</span>}
        </div>
      </div>
      {stats.data && <p className="text-xs text-muted">{stats.data.entities} entities · {stats.data.relationships} relationships in this workspace. Machine-extracted items are labelled and unreviewed until a person reviews them.</p>}

      {g.loading && !g.data ? <LoadingState label="Loading graph" lines={4} />
        : g.error ? (g.error.status === 503 || g.error.status === 404
          ? <Card><UnavailableNote>The knowledge graph service is not available. {g.error.message}</UnavailableNote></Card>
          : <ErrorState title="Could not load the graph" message={g.error.message} requestId={g.error.requestId} onRetry={g.reload} />)
        : !g.data || g.data.nodes.length === 0 ? <EmptyState title="The knowledge graph is empty" description="Entities appear here once they are created or extracted from records and documents. Nothing is shown until real entities exist." />
        : (
          <div className="grid gap-4 lg:grid-cols-[1fr_20rem]">
            <Card className="space-y-2 p-2 sm:p-3">
              {g.data.truncated && <p className="px-2 text-xs text-warm" role="status">Showing the most connected {g.data.nodes.length} nodes only. Raise the limit or filter by type to see more.</p>}
              <svg viewBox={`0 0 ${W} ${H}`} role="group" aria-label={`Knowledge graph with ${g.data.nodes.length} entities and ${g.data.links.length} relationships. Use Tab to move between entities.`} className="h-auto w-full rounded-md bg-bg-2/60">
                <g stroke="currentColor" className="text-muted/50">
                  {g.data.links.map((l) => {
                    const a = pos?.get(l.source); const b = pos?.get(l.target);
                    if (!a || !b) return null;
                    const hot = sel === l.source || sel === l.target;
                    return <line key={l.id} x1={a.x} y1={a.y} x2={b.x} y2={b.y} strokeWidth={hot ? 2.5 : 0.5 + l.weight} className={hot ? "text-accent" : undefined}><title>{l.type}</title></line>;
                  })}
                </g>
                {g.data.nodes.map((n) => <Node key={n.id} n={n} p={pos?.get(n.id)} selected={sel === n.id} onSelect={() => setSel(n.id)} />)}
              </svg>
              <ul className="flex flex-wrap gap-2 px-2 pb-1 text-xs" aria-label="Legend">
                {legend.map(([t, c]) => <li key={t} className="flex items-center gap-1.5"><span aria-hidden className="size-2.5 rounded-full" style={{ background: fill(t) }} />{t} ({c})</li>)}
              </ul>
              <details className="px-2 pb-1 text-sm">
                <summary className="cursor-pointer text-muted">List view of entities</summary>
                <ul className="mt-2 grid max-h-48 gap-1 overflow-y-auto sm:grid-cols-2">
                  {g.data.nodes.map((n) => <li key={n.id}><button type="button" className="w-full truncate rounded px-2 py-1 text-left hover:bg-white/8" aria-pressed={sel === n.id} onClick={() => setSel(n.id)}>{n.label} <span className="text-muted">· {n.type} · {n.degree}</span></button></li>)}
                </ul>
              </details>
            </Card>
            <Detail id={sel} onSelect={setSel} />
          </div>
        )}
    </div>
  );
}

function Node({ n, p, selected, onSelect }: { n: GraphNode; p: { x: number; y: number } | undefined; selected: boolean; onSelect: () => void }) {
  if (!p) return null;
  const r = 6 + Math.min(10, Math.sqrt(n.degree) * 2.5);
  const onKey = (e: KeyboardEvent) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); onSelect(); } };
  return (
    <g transform={`translate(${p.x} ${p.y})`} tabIndex={0} role="button" aria-pressed={selected} aria-label={`${n.label}, ${n.type}, ${n.status}, ${n.degree} connections`} onClick={onSelect} onKeyDown={onKey} className="cursor-pointer outline-none [&:focus-visible>circle]:stroke-[3] [&:focus-visible>circle]:stroke-white">
      <circle r={r} fill={fill(n.type)} stroke={selected ? "currentColor" : "rgba(0,0,0,.4)"} strokeWidth={selected ? 3 : 1} strokeDasharray={n.status === "extracted" ? "3 2" : undefined} className={selected ? "text-accent" : undefined} />
      <text y={r + 12} textAnchor="middle" fontSize={11} fill="currentColor" className="pointer-events-none select-none">{n.label.length > 22 ? `${n.label.slice(0, 21)}…` : n.label}</text>
    </g>
  );
}

function Detail({ id, onSelect }: { id: string | null; onSelect: (id: string) => void }) {
  const q = useLoad((s) => (id ? graphApi.neighbourhood(id, s) : Promise.resolve(null)), [id]);
  const nb: NeighbourhoodOut | null = q.data;
  if (!id) return <Card><p className="text-sm text-muted">Select an entity to see its description, evidence and neighbours. Dashed outlines mark machine-extracted, unreviewed entities.</p></Card>;
  if (q.loading) return <Card><LoadingState label="Loading entity" lines={3} /></Card>;
  if (q.error) return <ErrorState title="Could not load entity" message={q.error.message} requestId={q.error.requestId} onRetry={q.reload} />;
  if (!nb) return null;
  const c: EntityOut = nb.center;
  const byId = new Map(nb.nodes.map((n) => [n.id, n.name]));
  return (
    <Card className="space-y-3 text-sm" aria-live="polite">
      <div><h3 className="break-words font-semibold">{c.name}</h3><div className="mt-1 flex flex-wrap gap-1.5"><Badge>{c.type}</Badge><Badge tone={c.status === "reviewed" || c.status === "asserted" ? "ok" : c.status === "disputed" ? "danger" : "warm"}>{c.status}</Badge><Badge>{c.extraction_method}</Badge>{c.confidence !== null && <Badge>confidence {c.confidence.toFixed(2)}</Badge>}</div></div>
      {c.description && <p className="whitespace-pre-wrap break-words text-muted">{c.description}</p>}
      {c.aliases.length > 0 && <p className="text-xs text-muted">Aliases: {c.aliases.join(", ")}</p>}
      <section><h4 className="text-xs font-medium text-muted">Evidence</h4>{c.evidence.length === 0 ? <p className="text-xs text-muted">None recorded.</p> : <ul className="mt-1 space-y-1 text-xs">{c.evidence.map((e, i) => <li key={i} className="break-words"><span className="font-mono">{e.source_type}:{e.source_id.slice(0, 8)}</span>{e.quote ? ` “${e.quote}”` : ""}</li>)}</ul>}</section>
      <section><h4 className="text-xs font-medium text-muted">Relationships ({nb.edges.length}){nb.truncated ? " · truncated" : ""}</h4>
        <ul className="mt-1 space-y-1 text-xs">{nb.edges.map((e) => { const other = e.source_id === c.id ? e.target_id : e.source_id; return <li key={e.id}>{e.source_id === c.id ? "→" : "←"} <span className="text-muted">{e.type}</span> <button type="button" className="underline" onClick={() => onSelect(other)}>{byId.get(other) ?? other.slice(0, 8)}</button> <span className="text-muted">({e.evidence.length} evidence)</span></li>; })}</ul></section>
    </Card>
  );
}
