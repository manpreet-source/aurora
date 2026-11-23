"use client";
import type { ReactNode, SelectHTMLAttributes } from "react";
import { ErrorState } from "@/components/ui";
import { cn } from "@/lib/cn";
import type { ErrorInfo } from "./api";

export function LoadError({ error, onRetry, title }: { error: ErrorInfo; onRetry?: () => void; title?: string }) {
  const denied = error.status === 403;
  const missing = error.status === 404 || error.status === 503;
  return (
    <ErrorState
      title={title ?? (denied ? "Not permitted" : missing ? "Experiments unavailable" : "Could not load")}
      message={denied ? "Your role does not include this permission. Ask a workspace owner for access." : error.message}
      requestId={error.requestId}
      onRetry={denied ? undefined : onRetry}
    />
  );
}

export function Select({ className, ...rest }: SelectHTMLAttributes<HTMLSelectElement>) {
  return (
    <select
      className={cn("h-10 w-full rounded-lg border border-line-strong bg-bg-2 px-3 text-sm text-text disabled:opacity-50", className)}
      {...rest}
    />
  );
}

export function Stat({ name, value, tone }: { name: string; value: ReactNode; tone?: "warm" | "ok" | "danger" }) {
  const c = tone === "warm" ? "text-warm" : tone === "ok" ? "text-ok" : tone === "danger" ? "text-danger" : "text-text";
  return (
    <div>
      <dt className="text-xs text-muted">{name}</dt>
      <dd className={cn("mt-1 text-2xl font-semibold tabular-nums", c)}>{value}</dd>
    </div>
  );
}

export function KV({ name, children }: { name: string; children: ReactNode }) {
  return (
    <div className="min-w-0">
      <dt className="text-xs text-muted">{name}</dt>
      <dd className="mt-0.5 break-words text-sm">{children}</dd>
    </div>
  );
}

export function Json({ value, label }: { value: unknown; label: string }) {
  return (
    <pre tabIndex={0} aria-label={label} className="max-h-64 overflow-auto rounded-lg border border-line bg-bg-2 p-3 font-mono text-xs text-text">
      {JSON.stringify(value, null, 2)}
    </pre>
  );
}
