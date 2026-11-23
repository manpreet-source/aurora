"use client";
import type { ReactNode } from "react";
import { ErrorState } from "@/components/ui";
import type { ErrorInfo } from "./api";

/** 403 and 404/501/503 are reported as what they are (no permission / module unavailable), never as empty data. */
export function LoadError({ error, onRetry, what }: { error: ErrorInfo; onRetry: () => void; what: string }) {
  if (error.status === 403)
    return <ErrorState title={`Not permitted to view ${what}`} message="Your role lacks the learning:read permission. Ask a workspace admin." requestId={error.requestId} />;
  if (error.status === 404 || error.status === 501 || error.status === 503)
    return <ErrorState title={`${what} unavailable`} message={`The backend module that serves this is not loaded or not reachable (${error.message}). Nothing is shown rather than made-up values.`} requestId={error.requestId} onRetry={onRetry} />;
  return <ErrorState title={`Could not load ${what}`} message={error.message} requestId={error.requestId} onRetry={onRetry} />;
}

export function Stat({ label, value, hint }: { label: string; value: ReactNode; hint?: string }) {
  return (
    <div className="min-w-0">
      <dt className="text-xs text-muted">{label}</dt>
      <dd className="mt-1 text-xl font-semibold tabular-nums tracking-tight text-text">
        {value}
        {hint && <span className="mt-0.5 block text-[11px] font-normal tracking-normal text-muted">{hint}</span>}
      </dd>
    </div>
  );
}
