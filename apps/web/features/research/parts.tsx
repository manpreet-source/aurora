"use client";

import type { ReactNode } from "react";
import { Badge, ErrorState } from "@/components/ui";
import { toErrorInfo } from "./api";
import type { VerificationStatus } from "./api";
import { VERIFICATION, VERIFICATION_ORDER } from "./util";

export function ErrorBox({ error, title, onRetry }: { error: unknown; title?: string; onRetry?: () => void }) {
  const e = toErrorInfo(error);
  const denied = e.status === 403;
  return (
    <ErrorState
      title={title ?? (denied ? "Not permitted" : "Request failed")}
      message={denied ? "Your role does not include the permission this needs." : e.message}
      requestId={e.requestId}
      onRetry={denied ? undefined : onRetry}
    />
  );
}

export function VerificationBadge({ status }: { status: VerificationStatus }) {
  const v = VERIFICATION[status];
  return <Badge tone={v.tone} title={v.meaning}>{v.label}</Badge>;
}

/** Always-visible key so the five statuses are never conflated. */
export function VerificationLegend() {
  return (
    <details className="rounded-lg border border-line bg-surface/40 px-4 py-3 text-sm">
      <summary className="cursor-pointer text-xs font-medium text-muted">What the five verification statuses mean</summary>
      <dl className="mt-3 grid gap-2 sm:grid-cols-2">
        {VERIFICATION_ORDER.map((s) => (
          <div key={s} className="flex items-start gap-2">
            <dt className="shrink-0"><VerificationBadge status={s} /></dt>
            <dd className="text-xs text-muted">{VERIFICATION[s].meaning}</dd>
          </div>
        ))}
      </dl>
    </details>
  );
}

export function SelectField({
  id,
  value,
  onChange,
  children,
  ...rest
}: { id?: string; value: string; onChange: (v: string) => void; children: ReactNode; "aria-describedby"?: string; "aria-invalid"?: boolean; "aria-label"?: string }) {
  return (
    <select
      id={id}
      value={value}
      onChange={(e) => onChange(e.target.value)}
      className="h-10 w-full rounded-lg border border-line-strong bg-bg-2 px-3 text-sm text-text"
      {...rest}
    >
      {children}
    </select>
  );
}

export function Section({ children, label }: { children: ReactNode; label: string }) {
  return <section aria-label={label} className="space-y-4">{children}</section>;
}
