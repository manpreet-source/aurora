"use client";
import type { ReactNode } from "react";
import { Badge, type BadgeTone } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { ErrorState } from "@/components/ui/EmptyState";
import type { ApprovalStatus, Decision, RiskLevel, ScanVerdict } from "@/lib/api/types";
import type { ErrInfo, Paged } from "./api";

const risk: Record<RiskLevel, BadgeTone> = { low: "neutral", medium: "accent", high: "warm", critical: "danger" };
export const RiskBadge = ({ level }: { level: RiskLevel }) => <Badge tone={risk[level] ?? "neutral"}>{level}</Badge>;

const dec: Record<Decision, BadgeTone> = { allow: "ok", require_approval: "warm", deny: "danger" };
export const DecisionBadge = ({ d }: { d: Decision }) => <Badge tone={dec[d] ?? "neutral"}>{d.replace("_", " ")}</Badge>;

const verdict: Record<ScanVerdict, BadgeTone> = { clean: "ok", suspicious: "warm", blocked: "danger" };
export const VerdictBadge = ({ v }: { v: ScanVerdict }) => <Badge tone={verdict[v] ?? "neutral"}>{v}</Badge>;

const appr: Record<ApprovalStatus, BadgeTone> = { pending: "warm", approved: "ok", rejected: "danger", expired: "neutral", consumed: "neutral" };
export const ApprovalBadge = ({ s }: { s: ApprovalStatus }) => <Badge tone={appr[s] ?? "neutral"}>{s}</Badge>;

export function ErrBox({ error, onRetry, title }: { error: ErrInfo; onRetry?: () => void; title?: string }) {
  const denied = error.status === 403;
  return (
    <ErrorState
      title={title ?? (denied ? "Not permitted" : "Could not load")}
      message={denied ? "Your role does not include the permission for this section." : error.message}
      requestId={error.requestId}
      onRetry={denied ? undefined : onRetry}
    />
  );
}

export function LoadMore({ p }: { p: Pick<Paged<unknown>, "hasMore" | "more" | "loadingMore"> }): ReactNode {
  if (!p.hasMore) return null;
  return (
    <div className="mt-3 flex justify-center">
      <Button size="sm" onClick={p.more} loading={p.loadingMore}>Load more</Button>
    </div>
  );
}

export const mono = "font-mono text-xs break-all";

export function Select({ label, value, onChange, options }: { label: string; value: string; onChange: (v: string) => void; options: ReadonlyArray<readonly [string, string]> }) {
  return (
    <label className="flex flex-col gap-1 text-xs font-medium text-muted">
      {label}
      <select value={value} onChange={(e) => onChange(e.target.value)} className="h-10 rounded-lg border border-line-strong bg-bg-2 px-2 text-sm font-normal text-text">
        {options.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
      </select>
    </label>
  );
}
