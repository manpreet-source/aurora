"use client";
import Link from "next/link";
import type { ReactNode } from "react";
import { Badge, type BadgeTone } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { ErrorState } from "@/components/ui/EmptyState";
import { LoadingState } from "@/components/ui/Skeleton";
import { formatNumber } from "@/lib/format";
import { selfApi, useLoad, type Availability, type ErrInfo, type Paged, type ReleaseStatus, type Stage } from "./api";

export const mono = "font-mono text-xs break-all";

/** Pipeline order from CONTRACT section evo_pipeline (STAGE_TRANSITIONS). Terminal states are shown separately. */
export const STAGES: readonly Stage[] = ["observation", "diagnosis", "proposal", "experiment", "benchmark", "security_review", "approval", "deployment", "monitoring", "completed"];
export const label = (s: string): string => s.replace(/_/g, " ");

export function ErrBox({ error, onRetry, title }: { error: ErrInfo; onRetry?: () => void; title?: string }) {
  if (error.code === "approval_required") {
    return (
      <div role="alert" className="rounded-(--radius-card) border border-warm/30 bg-warm/5 p-4 text-sm">
        <p className="font-medium text-warm">Approval required</p>
        <p className="mt-1 text-muted">This action is bound to a human approval. Decide it in the Security Centre, then retry with that approval.</p>
        {error.approvalId && <p className={`${mono} mt-2`}>approval id: {error.approvalId}</p>}
        <Link href="/security" className="mt-2 inline-block text-accent underline underline-offset-2">Open Security approvals queue</Link>
      </div>
    );
  }
  const denied = error.status === 403;
  const missing = error.status === 404;
  return (
    <ErrorState
      title={title ?? (denied ? "Not permitted" : missing ? "Not available" : "Could not load")}
      message={denied ? "Your role does not include the permission for this section." : missing ? "The backend module for this section is not loaded on this server." : error.message}
      requestId={error.requestId}
      onRetry={denied || missing ? undefined : onRetry}
    />
  );
}

export function LoadMore({ p }: { p: Pick<Paged<unknown>, "hasMore" | "more" | "loadingMore"> }): ReactNode {
  if (!p.hasMore) return null;
  return <div className="mt-3 flex justify-center"><Button size="sm" onClick={p.more} loading={p.loadingMore}>Load more</Button></div>;
}

export function Select({ label: l, value, onChange, options }: { label: string; value: string; onChange: (v: string) => void; options: ReadonlyArray<readonly [string, string]> }) {
  return (
    <label className="flex flex-col gap-1 text-xs font-medium text-muted">
      {l}
      <select value={value} onChange={(e) => onChange(e.target.value)} className="h-10 rounded-lg border border-line-strong bg-bg-2 px-2 text-sm font-normal text-text">
        {options.map(([v, t]) => <option key={v} value={v}>{t}</option>)}
      </select>
    </label>
  );
}

const stageTone = (s: Stage): BadgeTone => (s === "rejected" ? "danger" : s === "rolled_back" ? "warm" : s === "completed" ? "ok" : "accent");
export const StageBadge = ({ s }: { s: Stage }) => <Badge tone={stageTone(s)}>{label(s)}</Badge>;

const relTone: Record<ReleaseStatus, BadgeTone> = { pending_approval: "warm", staged: "accent", active: "ok", monitoring: "accent", rolled_back: "warm", failed: "danger", completed: "ok" };
export const ReleaseBadge = ({ s }: { s: ReleaseStatus }) => <Badge tone={relTone[s] ?? "neutral"}>{label(s)}</Badge>;

const avTone: Record<Availability, BadgeTone> = { available: "ok", simulation: "warm", unverified: "warm", not_configured: "neutral", unavailable: "danger" };
export const AvailabilityBadge = ({ a }: { a: Availability }) => <Badge tone={avTone[a] ?? "neutral"}>{label(a)}</Badge>;
export const SimBadge = () => <Badge tone="warm" title="Produced by a deterministic stand-in, not a real model: not evidence of capability">simulated</Badge>;

/** Stage tracker: an ordered list; the current stage is marked with aria-current and a text label (not colour alone). */
export function StageTracker({ stage }: { stage: Stage }) {
  const terminal = stage === "rejected" || stage === "rolled_back";
  const idx = STAGES.indexOf(stage);
  return (
    <div>
      <ol aria-label="Pipeline stages" className="grid grid-cols-2 gap-1.5 sm:grid-cols-5">
        {STAGES.map((s, i) => {
          const done = !terminal && i < idx;
          const cur = !terminal && i === idx;
          return (
            <li
              key={s}
              aria-current={cur ? "step" : undefined}
              className={`rounded-md border px-2 py-1.5 text-xs ${cur ? "border-accent bg-accent/10 text-text" : done ? "border-ok/30 text-muted" : "border-line text-muted/70"}`}
            >
              <span className="tabular-nums text-[10px] opacity-70">{i + 1}</span> {label(s)}
              <span className="sr-only">{cur ? " (current stage)" : done ? " (passed)" : " (not reached)"}</span>
            </li>
          );
        })}
      </ol>
      {terminal && <p className="mt-2 text-xs text-warm">Ended: {label(stage)}. This proposal cannot advance further.</p>}
    </div>
  );
}

export function Json({ value, summary = "Raw record" }: { value: unknown; summary?: string }) {
  return (
    <details className="text-xs text-muted">
      <summary className="cursor-pointer">{summary}</summary>
      <pre className={`${mono} mt-1 max-h-64 overflow-auto whitespace-pre-wrap`}>{JSON.stringify(value, null, 2)}</pre>
    </details>
  );
}

export const num = (v: unknown, d = 3): string => (typeof v === "number" ? formatNumber(Number(v.toFixed(d))) : "n/a");

/** Key/value list of numeric metrics from the server. Non-numeric values are shown as text, nothing is invented. */
export function Metrics({ data, empty = "No metrics recorded." }: { data: Record<string, unknown> | null | undefined; empty?: string }) {
  const e = Object.entries(data ?? {});
  if (e.length === 0) return <p className="text-xs text-muted">{empty}</p>;
  return (
    <dl className="grid grid-cols-2 gap-x-4 gap-y-1 text-xs sm:grid-cols-3">
      {e.map(([k, v]) => (
        <div key={k} className="min-w-0">
          <dt className="truncate text-muted">{label(k)}</dt>
          <dd className="tabular-nums text-text">{typeof v === "number" ? num(v) : typeof v === "string" || typeof v === "boolean" ? String(v) : v == null ? "n/a" : JSON.stringify(v)}</dd>
        </div>
      ))}
    </dl>
  );
}

/** Approved, unconsumed approvals the caller may bind to an action. Manual paste stays available. */
export function ApprovalPicker({ value, onChange, id }: { value: string; onChange: (v: string) => void; id: string }) {
  const a = useLoad((s) => selfApi.approvedApprovals(s), "approved-approvals");
  const items = a.data?.items ?? [];
  return (
    <div className="space-y-1.5">
      <input
        id={id} value={value} onChange={(e) => onChange(e.target.value.trim())} placeholder="Approval id (UUID)" spellCheck={false} autoComplete="off"
        list={`${id}-list`} className="h-10 w-full rounded-lg border border-line-strong bg-bg-2 px-3 font-mono text-xs text-text"
      />
      <datalist id={`${id}-list`}>
        {items.map((x) => <option key={x.id} value={x.id}>{x.action}{x.resource ? ` on ${x.resource}` : ""}</option>)}
      </datalist>
      <p className="text-xs text-muted">
        {a.loading ? "Loading approved approvals..." : a.error ? "Could not list approvals; paste the id manually. " : items.length === 0 ? "No approved approvals yet. " : `${items.length} approved approval(s) suggested. `}
        Approvals are bound to the exact action, single use, and cannot be self-approved.{" "}
        <Link href="/security" className="text-accent underline underline-offset-2">Security approvals</Link>
      </p>
    </div>
  );
}

export { LoadingState };
