"use client";

import { useId, useRef, useState, type KeyboardEvent } from "react";
import { deriveCore, nodePosition, type CoreNode, type NodeState, type OverviewStateLike } from "./derive";

export interface CoreVizProps {
  /** Result of GET /api/v1/overview/state, or null while loading / on error. */
  state: OverviewStateLike | null;
  loading?: boolean;
  /** Error message (include request id upstream). Shown instead of any visual data. */
  error?: string | null;
  className?: string;
}

const SIZE = 460;
const C = SIZE / 2;
const R = 175;

const STROKE: Record<NodeState, string> = {
  unavailable: "stroke-muted/50",
  idle: "stroke-muted",
  ok: "stroke-accent",
  active: "stroke-accent-3",
  attention: "stroke-warm",
};
const FILL: Record<NodeState, string> = {
  unavailable: "fill-bg",
  idle: "fill-bg-2",
  ok: "fill-surface",
  active: "fill-surface",
  attention: "fill-surface",
};
const STATE_LABEL: Record<NodeState, string> = {
  unavailable: "unavailable",
  idle: "idle",
  ok: "ok",
  active: "active",
  attention: "needs attention",
};

export function CoreViz({ state, loading, error, className }: CoreVizProps) {
  const [selected, setSelected] = useState<string | null>(null);
  const refs = useRef<Record<string, SVGGElement | null>>({});
  const gradId = useId();

  if (error) {
    return (
      <div role="alert" className={className}>
        <p className="text-sm text-warm">Core state unavailable: {error}</p>
      </div>
    );
  }
  if (!state) {
    return (
      <div className={className} role="status" aria-live="polite">
        <p className="text-sm text-muted">{loading ? "Loading core state..." : "No core state to show."}</p>
      </div>
    );
  }

  const model = deriveCore(state);
  const sel = model.nodes.find((x) => x.id === selected) ?? null;

  const onKey = (e: KeyboardEvent<SVGGElement>, i: number, node: CoreNode) => {
    const len = model.nodes.length;
    let next = -1;
    if (e.key === "ArrowRight" || e.key === "ArrowDown") next = (i + 1) % len;
    else if (e.key === "ArrowLeft" || e.key === "ArrowUp") next = (i - 1 + len) % len;
    else if (e.key === "Home") next = 0;
    else if (e.key === "End") next = len - 1;
    else if (e.key === "Enter" || e.key === " ") {
      e.preventDefault();
      setSelected((cur) => (cur === node.id ? null : node.id));
      return;
    } else if (e.key === "Escape") {
      setSelected(null);
      return;
    }
    if (next >= 0) {
      e.preventDefault();
      refs.current[model.nodes[next].id]?.focus();
    }
  };

  const coreStroke = model.systemStatus === "ok" ? "stroke-accent" : "stroke-warm";

  return (
    <div className={className}>
      <svg
        viewBox={`0 0 ${SIZE} ${SIZE}`}
        role="group"
        aria-label={`AURORA core. ${model.headline}. System ${model.systemStatus}.`}
        className="mx-auto block h-auto w-full max-w-[480px]"
      >
        <defs>
          <radialGradient id={gradId}>
            <stop offset="0%" className="[stop-color:var(--color-accent-3)]" stopOpacity={model.working ? 0.9 : 0.35} />
            <stop offset="60%" className="[stop-color:var(--color-accent)]" stopOpacity={model.working ? 0.5 : 0.18} />
            <stop offset="100%" className="[stop-color:var(--color-accent-2)]" stopOpacity={0.05} />
          </radialGradient>
        </defs>

        <circle cx={C} cy={C} r={R} className="fill-none stroke-white/10" strokeWidth={1} />

        {model.nodes.map((node, i) => {
          const p = nodePosition(i, model.nodes.length, C, C, R);
          return (
            <line key={`l-${node.id}`} x1={C} y1={C} x2={p.x} y2={p.y}
              className={node.state === "unavailable" ? "stroke-white/10" : "stroke-white/15"}
              strokeWidth={1} strokeDasharray={node.state === "unavailable" ? "3 4" : undefined} />
          );
        })}

        {/* Core: pulses only while the backend reports running tasks. */}
        <circle cx={C} cy={C} r={62} fill={`url(#${gradId})`}
          className={model.working ? "motion-safe:animate-pulse" : undefined} />
        <circle cx={C} cy={C} r={44} className={`fill-bg-2 ${coreStroke}`} strokeWidth={1.5} />
        <text x={C} y={C - 2} textAnchor="middle" className="fill-text text-[13px] font-medium tracking-[0.2em]">AURORA</text>
        <text x={C} y={C + 15} textAnchor="middle" className="fill-muted text-[9px]">{model.systemStatus}</text>

        {model.nodes.map((node, i) => {
          const p = nodePosition(i, model.nodes.length, C, C, R);
          const isSel = node.id === selected;
          return (
            <g
              key={node.id}
              ref={(el) => { refs.current[node.id] = el; }}
              role="button"
              tabIndex={i === 0 && !selected ? 0 : node.id === selected ? 0 : -1}
              aria-pressed={isSel}
              aria-label={`${node.label}: ${node.metric}, ${STATE_LABEL[node.state]}`}
              onClick={() => setSelected(isSel ? null : node.id)}
              onKeyDown={(e) => onKey(e, i, node)}
              className="cursor-pointer outline-none [&:focus-visible>circle:first-child]:stroke-accent-3 [&:focus-visible>circle:first-child]:stroke-[3]"
            >
              <circle cx={p.x} cy={p.y} r={isSel ? 27 : 24}
                className={`${FILL[node.state]} ${STROKE[node.state]}`} strokeWidth={isSel ? 2.5 : 1.5}
                strokeDasharray={node.state === "unavailable" ? "3 3" : undefined} />
              <text x={p.x} y={p.y + 3} textAnchor="middle" className="pointer-events-none fill-text text-[8px]">
                {node.label}
              </text>
            </g>
          );
        })}
      </svg>

      <p className="mt-2 text-center text-sm text-text" role="status" aria-live="polite">{model.headline}</p>
      <p className="mt-1 text-center text-xs text-muted">
        Generated {state.generated_at}. Showing reported state only; no activity is inferred.
      </p>

      <div className="mt-4 min-h-24 rounded-lg border border-white/10 bg-bg-2 p-4" aria-live="polite">
        {sel ? (
          <>
            <h3 className="text-sm font-medium text-text">
              {sel.label} <span className="text-muted">({STATE_LABEL[sel.state]})</span>
            </h3>
            <p className="mt-1 text-sm tabular-nums text-text">{sel.metric}</p>
            <ul className="mt-2 space-y-0.5 text-xs tabular-nums text-muted">
              {sel.details.map((d) => <li key={d}>{d}</li>)}
            </ul>
            <a href={sel.href} className="mt-3 inline-block text-xs text-accent underline underline-offset-2 focus-visible:outline-2 focus-visible:outline-accent-3">
              Open {sel.label}
            </a>
          </>
        ) : (
          <p className="text-xs text-muted">Select a node (click, or Tab then arrow keys and Enter) to see its reported details.</p>
        )}
      </div>
    </div>
  );
}
