"use client";

import { useMemo, useState, type ReactNode } from "react";
import { Badge, Button, Card, CardHeader, EmptyState, ErrorState, LoadingState, Table, TBody, Td, Th, THead, Tr, UnavailableNote } from "@/components/ui";
import { cn } from "@/lib/cn";
import { formatDuration, formatNumber, formatPercent, formatUsd } from "@/lib/format";
import type { UsageBucket } from "@/lib/api/types";
import { BarChart, Meter } from "./BarChart";
import { RANGES, bucketsToCsv, errorRate, fillDays, pointsToCsv, totalTokens, type Metric, type RangeDays } from "./model";
import { useAnalytics, type SectionState } from "./useAnalytics";

const METRICS: { id: Metric; label: string }[] = [
  { id: "requests", label: "Requests" },
  { id: "tokens", label: "Tokens" },
  { id: "cost_usd", label: "Cost" },
];

function download(name: string, text: string): void {
  const url = URL.createObjectURL(new Blob([text], { type: "text/csv;charset=utf-8" }));
  const a = document.createElement("a");
  a.href = url;
  a.download = name;
  a.click();
  URL.revokeObjectURL(url);
}

function Section<T>({ state, label, children, empty }: { state: SectionState<T>; label: string; children: (d: T) => ReactNode; empty?: (d: T) => boolean }) {
  const { data, error, loading } = state;
  return (
    <>
      {error && <ErrorState title={`${label}: ${data ? "showing last known data" : "could not load"}`} message={error.message} requestId={error.requestId} />}
      {loading && !data && !error && <LoadingState label={`Loading ${label}`} lines={4} />}
      {data && (empty?.(data) ? <EmptyState title="No data in this range" description="Nothing has been recorded yet. Send a chat message or run a task to generate real usage." /> : children(data))}
    </>
  );
}

function Stat({ label, value, hint }: { label: string; value: string; hint?: string }) {
  return (
    <div className="rounded-(--radius-card) border border-line bg-surface/60 p-4">
      <p className="text-xs text-muted">{label}</p>
      <p className="mt-1 text-2xl font-semibold tracking-tight text-text">{value}</p>
      {hint && <p className="mt-0.5 text-xs text-muted">{hint}</p>}
    </div>
  );
}

export function AnalyticsView() {
  const [days, setDays] = useState<RangeDays>(30);
  const [metric, setMetric] = useState<Metric>("requests");
  const [groupBy, setGroupBy] = useState<"model" | "provider">("model");
  const a = useAnalytics(days);
  const summary = groupBy === "model" ? a.byModel : a.byProvider;
  const filled = useMemo(() => (a.series.data ? fillDays(a.series.data, days) : null), [a.series.data, days]);
  const totals = a.byModel.data?.totals ?? null;

  return (
    <div className="mx-auto w-full max-w-7xl space-y-6 px-4 py-6 sm:px-6 lg:px-8">
      <header className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight text-text">Analytics</h1>
          <p className="mt-1 text-sm text-muted">Model usage, cost, latency and task outcomes recorded by this Aurora instance.</p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <div role="group" aria-label="Time range" className="flex rounded-lg border border-line-strong p-0.5">
            {RANGES.map((r) => (
              <button
                key={r}
                type="button"
                aria-pressed={days === r}
                onClick={() => setDays(r)}
                className={cn("h-7 rounded-md px-2.5 text-xs", days === r ? "bg-white/10 text-text" : "text-muted hover:text-text")}
              >
                {r}d
              </button>
            ))}
          </div>
          <Button size="sm" onClick={a.refresh} loading={a.refreshing}>Refresh</Button>
        </div>
      </header>

      <section aria-label="Totals" className="space-y-3">
        <Section state={a.byModel} label="Usage totals">
          {(s) => (
            <>
              <div className="grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-6">
                <Stat label="Requests" value={formatNumber(s.totals.requests)} />
                <Stat label="Tokens" value={formatNumber(totalTokens(s.totals))} hint={`${formatNumber(s.totals.prompt_tokens)} in / ${formatNumber(s.totals.completion_tokens)} out`} />
                <Stat label="Cost" value={formatUsd(s.totals.cost_usd)} />
                <Stat label="Error rate" value={formatPercent(errorRate(s.totals), 1)} hint={`${formatNumber(s.totals.errors)} failed`} />
                <Stat label="Avg latency" value={s.totals.requests ? formatDuration(s.totals.avg_latency_ms) : "—"} />
                <Stat label="p95 latency" value={formatDuration(s.totals.p95_latency_ms)} />
              </div>
              {s.simulated_requests > 0 && (
                <p className="text-xs text-warm">
                  <Badge tone="warm">simulated</Badge> {formatNumber(s.simulated_requests)} of these requests came from the built-in deterministic simulator, not a real model; they are included in the totals.
                </p>
              )}
            </>
          )}
        </Section>
      </section>

      <Card>
        <CardHeader
          title="Daily usage"
          description={`Last ${days} days (UTC). Days without traffic show zero.`}
          actions={
            <div className="flex items-center gap-2">
              <div role="group" aria-label="Metric" className="flex rounded-lg border border-line-strong p-0.5">
                {METRICS.map((m) => (
                  <button key={m.id} type="button" aria-pressed={metric === m.id} onClick={() => setMetric(m.id)} className={cn("h-7 rounded-md px-2.5 text-xs", metric === m.id ? "bg-white/10 text-text" : "text-muted hover:text-text")}>
                    {m.label}
                  </button>
                ))}
              </div>
              <Button size="sm" variant="ghost" disabled={!filled} onClick={() => filled && download(`aurora-usage-daily-${days}d.csv`, pointsToCsv(filled))}>Export CSV</Button>
            </div>
          }
        />
        <Section state={a.series} label="Daily usage" empty={(d) => d.length === 0}>
          {() => filled && <BarChart points={filled} metric={metric} />}
        </Section>
      </Card>

      <Card>
        <CardHeader
          title="Breakdown"
          description="Cost and latency by routed target."
          actions={
            <div className="flex items-center gap-2">
              <div role="group" aria-label="Group by" className="flex rounded-lg border border-line-strong p-0.5">
                {(["model", "provider"] as const).map((g) => (
                  <button key={g} type="button" aria-pressed={groupBy === g} onClick={() => setGroupBy(g)} className={cn("h-7 rounded-md px-2.5 text-xs capitalize", groupBy === g ? "bg-white/10 text-text" : "text-muted hover:text-text")}>
                    {g}
                  </button>
                ))}
              </div>
              <Button size="sm" variant="ghost" disabled={!summary.data?.buckets.length} onClick={() => summary.data && download(`aurora-usage-by-${groupBy}-${days}d.csv`, bucketsToCsv(summary.data.buckets))}>Export CSV</Button>
            </div>
          }
        />
        <Section state={summary} label="Breakdown" empty={(d) => d.buckets.length === 0}>
          {(s) => <BreakdownTable buckets={s.buckets} groupBy={groupBy} />}
        </Section>
      </Card>

      <div className="grid gap-6 lg:grid-cols-2">
        <Card>
          <CardHeader title="Tasks" description="All-time counts by status; success rate over 7 days." />
          <Section state={a.tasks} label="Task statistics">
            {(t) => {
              const entries = Object.entries(t.counts_by_status).sort((x, y) => y[1] - x[1]);
              const max = Math.max(0, ...entries.map(([, n]) => n));
              return (
                <div className="space-y-4">
                  <div className="grid grid-cols-2 gap-3">
                    <Stat label="Success rate (7d)" value={formatPercent(t.success_rate_7d, 0)} hint={t.success_rate_7d == null ? "No finished tasks yet" : undefined} />
                    <Stat label="Avg duration" value={t.avg_duration_seconds == null ? "—" : formatDuration(t.avg_duration_seconds * 1000)} />
                  </div>
                  {entries.length === 0 ? (
                    <EmptyState title="No tasks yet" description="Submitted tasks will be counted here." />
                  ) : (
                    <ul className="space-y-2">
                      {entries.map(([status, n]) => (
                        <li key={status} className="grid grid-cols-[6rem_1fr_3rem] items-center gap-3 text-sm">
                          <span className="text-muted">{status}</span>
                          <Meter value={n} max={max} />
                          <span className="text-right text-text">{formatNumber(n)}</span>
                        </li>
                      ))}
                    </ul>
                  )}
                </div>
              );
            }}
          </Section>
        </Card>

        <Card>
          <CardHeader title="Last 24 hours" description="From the live system state." />
          <Section state={a.overview} label="System state">
            {(o) =>
              o.usage_24h ? (
                <div className="space-y-3">
                  <div className="grid grid-cols-2 gap-3">
                    <Stat label="Requests" value={formatNumber(o.usage_24h.requests)} />
                    <Stat label="Tokens" value={formatNumber(o.usage_24h.tokens)} />
                    <Stat label="Cost" value={formatUsd(o.usage_24h.cost_usd)} />
                    <Stat label="Errors" value={formatNumber(o.usage_24h.errors)} />
                  </div>
                  {o.usage_24h.simulated_requests > 0 && <p className="text-xs text-warm"><Badge tone="warm">simulated</Badge> {formatNumber(o.usage_24h.simulated_requests)} requests were simulated.</p>}
                </div>
              ) : (
                <UnavailableNote>{o.unavailable.includes("usage_24h") ? "The usage module did not report." : "No 24-hour usage section was returned."}</UnavailableNote>
              )
            }
          </Section>
        </Card>
      </div>
      {totals == null && !a.byModel.loading && !a.byModel.error && <span className="sr-only">No usage totals available.</span>}
    </div>
  );
}

function BreakdownTable({ buckets, groupBy }: { buckets: UsageBucket[]; groupBy: string }) {
  const maxCost = Math.max(0, ...buckets.map((b) => b.cost_usd));
  return (
    <div className="overflow-x-auto">
      <Table caption={`Usage by ${groupBy}`}>
        <THead>
          <Tr>
            <Th className="capitalize">{groupBy}</Th>
            <Th className="text-right">Requests</Th>
            <Th className="text-right">Errors</Th>
            <Th className="text-right">Tokens</Th>
            <Th className="text-right">Avg latency</Th>
            <Th className="text-right">p95</Th>
            <Th>Cost</Th>
          </Tr>
        </THead>
        <TBody>
          {buckets.map((b) => (
            <Tr key={b.key}>
              <Td className="max-w-64 truncate font-mono text-xs" title={b.key}>{b.key || "(unknown)"}</Td>
              <Td className="text-right">{formatNumber(b.requests)}</Td>
              <Td className="text-right">{formatNumber(b.errors)}</Td>
              <Td className="text-right">{formatNumber(totalTokens(b))}</Td>
              <Td className="text-right">{formatDuration(b.avg_latency_ms)}</Td>
              <Td className="text-right">{formatDuration(b.p95_latency_ms)}</Td>
              <Td className="min-w-32">
                <div className="flex items-center gap-2"><span className="w-16 text-right">{formatUsd(b.cost_usd)}</span><Meter value={b.cost_usd} max={maxCost} /></div>
              </Td>
            </Tr>
          ))}
        </TBody>
      </Table>
    </div>
  );
}
