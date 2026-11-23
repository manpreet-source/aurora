"use client";
import type { ReactNode } from "react";
import { ErrorState } from "@/components/ui/EmptyState";
import { LoadingState } from "@/components/ui/Skeleton";
import { isApiError } from "@/lib/api/errors";
import type { PollingResult } from "@/lib/api/hooks/use-polling";
import { cn } from "@/lib/cn";

export function errMessage(e: unknown): string {
  return e instanceof Error ? e.message : "Unexpected error";
}
export function errRequestId(e: unknown): string | null {
  return isApiError(e) ? e.requestId : null;
}

/** Renders loading / error / content for a polling query. 403 is shown as a permission note, not a failure. */
export function Async<T>({ q, label, children }: { q: PollingResult<T>; label: string; children: (d: T) => ReactNode }) {
  if (q.data !== undefined) return <>{children(q.data)}</>;
  if (q.error) {
    const denied = isApiError(q.error) && (q.error.status === 403);
    return (
      <ErrorState
        title={denied ? `${label}: access denied` : `Could not load ${label.toLowerCase()}`}
        message={errMessage(q.error)}
        requestId={errRequestId(q.error)}
        onRetry={denied ? undefined : () => void q.refetch()}
      />
    );
  }
  return <LoadingState label={`Loading ${label.toLowerCase()}`} lines={4} />;
}

export function Toggle({ checked, onChange, label, hint, disabled }: { checked: boolean; onChange: (v: boolean) => void; label: string; hint?: string; disabled?: boolean }) {
  return (
    <label className={cn("flex items-start justify-between gap-4 py-2", disabled && "opacity-60")}>
      <span className="min-w-0">
        <span className="block text-sm text-text">{label}</span>
        {hint && <span className="mt-0.5 block text-xs text-muted">{hint}</span>}
      </span>
      <input
        type="checkbox"
        role="switch"
        checked={checked}
        disabled={disabled}
        onChange={(e) => onChange(e.target.checked)}
        className="mt-1 size-5 shrink-0 accent-accent"
      />
    </label>
  );
}

export function Stat({ label, value, hint }: { label: string; value: ReactNode; hint?: string }) {
  return (
    <div className="min-w-0">
      <dt className="text-xs text-muted">{label}</dt>
      <dd className="mt-0.5 truncate text-sm font-medium tabular-nums text-text" title={typeof value === "string" ? value : undefined}>{value}</dd>
      {hint && <p className="text-[11px] text-muted">{hint}</p>}
    </div>
  );
}

export const READ_ONLY_NOTE = "Your role can view this section but not change it.";

export const can = (perms: string[], p: string): boolean => perms.includes("*") || perms.includes(p);
