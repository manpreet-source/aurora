"use client";
import { Badge, type BadgeTone } from "@/components/ui/Badge";
import { ErrorState } from "@/components/ui/EmptyState";
import { SimulatedBadge } from "@/components/shell/SimulatedBadge";
import type { CircuitState, ProviderStatus } from "@/lib/api/types";
import type { ErrInfo } from "./api";

const statusTone: Record<ProviderStatus, BadgeTone> = { healthy: "ok", degraded: "warm", down: "danger", unconfigured: "neutral" };
export function StatusBadge({ status }: { status: ProviderStatus }) {
  return <Badge tone={statusTone[status]}>{status}</Badge>;
}

const circuitTone: Record<CircuitState, BadgeTone> = { closed: "ok", half_open: "warm", open: "danger" };
export function CircuitBadge({ state }: { state: CircuitState }) {
  return <Badge tone={circuitTone[state]}>{state.replace("_", "-")}</Badge>;
}

export { SimulatedBadge };

export function ErrBox({ error, title, onRetry }: { error: ErrInfo; title?: string; onRetry?: () => void }) {
  const forbidden = error.status === 403;
  return (
    <ErrorState
      title={title ?? (forbidden ? "Not permitted" : "Could not load")}
      message={forbidden ? "Your role does not include this permission." : error.message}
      requestId={error.requestId}
      onRetry={forbidden ? undefined : onRetry}
    />
  );
}

export function ctxLabel(n: number | null): string {
  if (n == null) return "unknown";
  return n >= 1000 ? `${Math.round(n / 1000)}k` : String(n);
}

export function SelectField({ id, value, onChange, children, className, ...rest }: React.SelectHTMLAttributes<HTMLSelectElement> & { id?: string }) {
  return (
    <select
      id={id}
      value={value}
      onChange={onChange}
      className={`h-10 w-full rounded-lg border border-line-strong bg-bg-2 px-3 text-sm text-text disabled:opacity-50 ${className ?? ""}`}
      {...rest}
    >
      {children}
    </select>
  );
}
