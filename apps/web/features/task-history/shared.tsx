"use client";
import { Badge, ErrorState } from "@/components/ui";
import { isApiError } from "@/lib/api/errors";
import type { TaskStatus } from "@/lib/api/types";
import { clamp01, statusLabel, statusTone } from "./logic";

export function StatusBadge({ status }: { status: TaskStatus | string }) {
  return <Badge tone={statusTone(status)}>{statusLabel(status)}</Badge>;
}

export function ProgressBar({ value, label }: { value: number; label: string }) {
  const pct = Math.round(clamp01(value) * 100);
  return (
    <div className="flex items-center gap-2">
      <div role="progressbar" aria-label={label} aria-valuemin={0} aria-valuemax={100} aria-valuenow={pct}
        className="h-1.5 w-full min-w-16 overflow-hidden rounded-full bg-white/8">
        <div className="h-full rounded-full bg-linear-to-r from-accent to-accent-2 transition-[width] duration-300" style={{ width: `${pct}%` }} />
      </div>
      <span className="w-9 text-right text-xs tabular-nums text-muted">{pct}%</span>
    </div>
  );
}

export function ApiErrorState({ error, title, onRetry }: { error: unknown; title?: string; onRetry?: () => void }) {
  const e = isApiError(error) ? error : null;
  const message = e ? e.message : error instanceof Error ? error.message : "Request failed";
  return <ErrorState title={title} message={message} requestId={e?.requestId} onRetry={onRetry} />;
}

export const errMessage = (e: unknown): string => (e instanceof Error ? e.message : "Request failed");
