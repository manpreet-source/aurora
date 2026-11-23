"use client";
import type { ReactNode } from "react";
import { Badge, type BadgeTone } from "@/components/ui/Badge";
import { ErrorState } from "@/components/ui/EmptyState";
import { toErr } from "./api";

const status: Record<string, BadgeTone> = {
  enabled: "ok", succeeded: "ok", resolved: "ok", completed: "ok", delegated: "accent",
  draft: "neutral", disabled: "neutral", pending: "warm", queued: "warm", running: "accent",
  waiting_approval: "warm", open: "warm", escalated: "warm",
  retired: "danger", failed: "danger", cancelled: "neutral", limit_exceeded: "danger",
  rejected_cycle: "danger", rejected_depth: "danger", rejected_scope: "danger",
};
export const StatusBadge = ({ s }: { s: string }) => <Badge tone={status[s] ?? "neutral"}>{s.replace(/_/g, " ")}</Badge>;

const risk: Record<string, BadgeTone> = { low: "neutral", medium: "accent", high: "warm", critical: "danger" };
export const RiskBadge = ({ level }: { level: string }) => <Badge tone={risk[level] ?? "neutral"}>risk ceiling: {level}</Badge>;

export function ErrBox({ error, onRetry, title }: { error: unknown; onRetry?: () => void; title?: string }) {
  const e = toErr(error);
  const denied = e.status === 403;
  return (
    <ErrorState
      title={title ?? (denied ? "Not permitted" : "Could not load")}
      message={denied ? "Your role does not include the permission for this section." : e.message}
      requestId={e.requestId}
      onRetry={denied ? undefined : onRetry}
    />
  );
}

export function Select({ label, value, onChange, options, disabled }: { label: string; value: string; onChange: (v: string) => void; options: ReadonlyArray<readonly [string, string]>; disabled?: boolean }) {
  return (
    <label className="flex flex-col gap-1 text-xs font-medium text-muted">
      {label}
      <select disabled={disabled} value={value} onChange={(e) => onChange(e.target.value)} className="h-10 rounded-lg border border-line-strong bg-bg-2 px-2 text-sm font-normal text-text disabled:opacity-50">
        {options.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
      </select>
    </label>
  );
}

export function CheckList({ legend, items, selected, onToggle, disabled }: { legend: string; items: ReadonlyArray<readonly [string, string]>; selected: string[]; onToggle: (v: string) => void; disabled?: boolean }) {
  return (
    <fieldset disabled={disabled} className="min-w-0">
      <legend className="mb-1.5 text-xs font-medium text-muted">{legend}</legend>
      <div className="grid gap-1.5 sm:grid-cols-2">
        {items.map(([v, d]) => (
          <label key={v} className="flex items-start gap-2 rounded-lg border border-line px-2.5 py-2 text-sm has-checked:border-accent/50 has-checked:bg-accent/5">
            <input type="checkbox" className="mt-0.5 size-4 accent-accent" checked={selected.includes(v)} onChange={() => onToggle(v)} />
            <span className="min-w-0"><span className="block font-mono text-xs">{v}</span>{d && <span className="block text-xs text-muted">{d}</span>}</span>
          </label>
        ))}
      </div>
    </fieldset>
  );
}

export const Dl = ({ rows }: { rows: ReadonlyArray<readonly [string, ReactNode]> }) => (
  <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-1.5 text-sm">
    {rows.map(([k, v]) => (<div key={k} className="contents"><dt className="text-muted">{k}</dt><dd className="min-w-0 break-words">{v}</dd></div>))}
  </dl>
);

export const when = (iso: string | null | undefined) => (iso ? new Date(iso).toLocaleString() : "-");
