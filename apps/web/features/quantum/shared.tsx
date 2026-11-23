"use client";
import { Badge, type BadgeTone } from "@/components/ui/Badge";
import { ErrorState } from "@/components/ui/EmptyState";
import { toErr } from "./api";
import { pct, toBars } from "./logic";
import type { Availability, JobState } from "./types";

const avail: Record<Availability, BadgeTone> = { available: "ok", simulation: "accent", unverified: "warm", not_configured: "neutral", unavailable: "danger" };
export const AvailBadge = ({ a }: { a: Availability }) => <Badge tone={avail[a] ?? "neutral"}>{String(a).replace(/_/g, " ")}</Badge>;

const state: Record<JobState, BadgeTone> = { queued: "warm", running: "accent", succeeded: "ok", failed: "danger", cancelled: "neutral" };
export const StateBadge = ({ s }: { s: JobState }) => <Badge tone={state[s] ?? "neutral"}>{s}</Badge>;

export function ErrBox({ error, onRetry, title }: { error: unknown; onRetry?: () => void; title?: string }) {
  const e = toErr(error);
  const denied = e.status === 403;
  return (
    <ErrorState
      title={title ?? (denied ? "Not permitted" : "Could not load")}
      message={denied ? "Your role does not include the quantum permission needed for this action." : e.message}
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

/** Horizontal bar histogram as a semantic list; every bar carries its numeric value as text. */
export function Histogram({ title, data, total, unit }: { title: string; data: Record<string, number> | null | undefined; total?: number; unit: "fraction" | "count" }) {
  const bars = toBars(data, total);
  const max = bars.reduce((m, b) => Math.max(m, b.value), 0) || 1;
  const shown = bars.slice(0, 64);
  return (
    <figure>
      <figcaption className="mb-2 text-xs font-medium text-muted">{title}</figcaption>
      <ul className="max-h-80 space-y-1.5 overflow-y-auto pr-1" aria-label={title}>
        {shown.map((b) => (
          <li key={b.key} className="grid grid-cols-[minmax(3rem,7rem)_1fr_4.5rem] items-center gap-3 text-xs">
            <span className="truncate font-mono text-text" title={b.key}>|{b.key}&gt;</span>
            <span className="h-3 overflow-hidden rounded-full bg-white/6" aria-hidden="true">
              <span className="block h-full rounded-full bg-linear-to-r from-accent to-accent-2 motion-safe:transition-[width] motion-safe:duration-500" style={{ width: `${Math.max(1, (b.value / max) * 100)}%` }} />
            </span>
            <span className="text-right tabular-nums text-muted">{unit === "fraction" ? pct(b.value) : b.value}</span>
          </li>
        ))}
      </ul>
      {bars.length > shown.length && <p className="mt-2 text-xs text-muted">Showing the {shown.length} largest of {bars.length} outcomes.</p>}
    </figure>
  );
}
