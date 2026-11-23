"use client";

import Link from "next/link";
import type { ReactNode } from "react";
import { Badge } from "@/components/ui/Badge";
import { LoadingState } from "@/components/ui/Skeleton";
import { formatPercent, formatRelative } from "@/lib/format";
import { ShellApiError } from "./shell-api";
import type { Section, ShellData } from "./useShellData";

function Block({ title, href, children }: { title: string; href: string; children: ReactNode }) {
  return (
    <section className="border-b border-line px-5 py-4 last:border-0">
      <div className="mb-3 flex items-center justify-between">
        <h2 className="text-xs font-semibold uppercase tracking-wide text-muted">{title}</h2>
        <Link href={href} className="text-xs text-accent hover:underline">Open</Link>
      </div>
      {children}
    </section>
  );
}

function SectionState<T>({ s, what, children }: { s: Section<T>; what: string; children: (d: T) => ReactNode }) {
  if (!s.loaded) return <LoadingState label={`Loading ${what}`} lines={2} />;
  if (s.error || s.data === null) {
    const e = s.error;
    if (e instanceof ShellApiError && e.status === 403) return <p className="text-sm text-muted">Your role cannot view {what}.</p>;
    return (
      <p role="alert" className="text-sm text-warm">
        {what[0]!.toUpperCase() + what.slice(1)} unavailable. <span className="text-muted">{e?.message}</span>
        {e instanceof ShellApiError && e.requestId && <span className="mt-1 block font-mono text-xs text-muted">request id: {e.requestId}</span>}
      </p>
    );
  }
  return <>{children(s.data)}</>;
}

/** Right-hand panel: active task and pending approvals, straight from the API. No placeholders. */
export function IntelligencePanel({ data }: { data: ShellData }) {
  return (
    <div className="flex h-full flex-col overflow-y-auto">
      <Block title="Active task" href="/task-history">
        <SectionState s={data.tasks} what="tasks">
          {(tasks) =>
            tasks.length === 0 ? (
              <p className="text-sm text-muted">No task is running.</p>
            ) : (
              <ul className="space-y-3">
                {tasks.map((t) => (
                  <li key={t.id}>
                    <div className="flex items-start justify-between gap-2">
                      <span className="min-w-0 truncate text-sm" title={t.title}>{t.title}</span>
                      <Badge tone={t.status === "waiting_approval" ? "warm" : "accent"}>{t.status.replace("_", " ")}</Badge>
                    </div>
                    <div
                      role="progressbar"
                      aria-label={`Progress of ${t.title}`}
                      aria-valuemin={0}
                      aria-valuemax={100}
                      aria-valuenow={Math.round(t.progress * 100)}
                      className="mt-2 h-1 overflow-hidden rounded-full bg-white/8"
                    >
                      <div className="h-full bg-linear-to-r from-accent to-accent-2" style={{ width: formatPercent(Math.min(1, Math.max(0, t.progress))) }} />
                    </div>
                    <p className="mt-1 text-xs text-muted">{t.kind} · {formatPercent(t.progress)} · updated {formatRelative(t.updated_at)}</p>
                  </li>
                ))}
              </ul>
            )
          }
        </SectionState>
      </Block>
      <Block title="Approvals" href="/security">
        <SectionState s={data.approvals} what="approvals">
          {(items) =>
            items.length === 0 ? (
              <p className="text-sm text-muted">No approvals waiting.</p>
            ) : (
              <ul className="space-y-3">
                {items.map((a) => (
                  <li key={a.id} className="text-sm">
                    <div className="flex items-start justify-between gap-2">
                      <span className="min-w-0 break-words font-mono text-xs">{a.action}</span>
                      <Badge tone={a.risk_level === "high" || a.risk_level === "critical" ? "danger" : "warm"}>{a.risk_level}</Badge>
                    </div>
                    {a.resource && <p className="mt-0.5 truncate text-xs text-muted" title={a.resource}>{a.resource}</p>}
                    <p className="mt-0.5 text-xs text-muted">requested {formatRelative(a.created_at)} · expires {formatRelative(a.expires_at)}</p>
                  </li>
                ))}
              </ul>
            )
          }
        </SectionState>
      </Block>
    </div>
  );
}
