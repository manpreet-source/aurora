"use client";

import Link from "next/link";
import { useState, type ReactNode } from "react";
import { Badge, Button, Card, CardHeader, EmptyState, ErrorState, LoadingState, Skeleton, UnavailableNote } from "@/components/ui";
import type { BadgeTone } from "@/components/ui";
import { cn } from "@/lib/cn";
import { formatDateTime, formatNumber, formatRelative, formatUsd } from "@/lib/format";
import type { Maturity, ModuleStatusOut, OverviewState } from "@/lib/api/types";
import { CoreViz } from "@/features/core-viz";
import { SECTION_LINKS, formatUptime, groupModules, orderedStatusCounts, type OverviewStateExt, type SectionKey } from "./model";
import { useOverview } from "./useOverview";

const maturityTone: Record<Maturity, BadgeTone> = { implemented: "ok", partial: "accent", simulated: "warm", planned: "neutral", research: "neutral" };
const activityTone: Record<ModuleStatusOut["status"], BadgeTone> = { active: "ok", degraded: "warm", planned: "neutral", research: "neutral", error: "danger", skipped: "warm" };
const severityTone = { info: "neutral", warning: "warm", critical: "danger" } as const;

export function OverviewView() {
  const [auto, setAuto] = useState(true);
  const { data, error, loading, refreshing, refresh } = useOverview(auto);

  return (
    <div className="mx-auto w-full max-w-7xl space-y-6 px-4 py-6 sm:px-6 lg:px-8">
      <header className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight text-text">Command centre</h1>
          <p className="mt-1 text-sm text-muted">
            {data ? <>Live state as of {formatDateTime(data.generated_at)} ({formatRelative(data.generated_at)}).</> : "Real system state. Numbers are shown only when the backend reports them."}
          </p>
        </div>
        <div className="flex items-center gap-2">
          <label className="flex cursor-pointer items-center gap-2 text-xs text-muted">
            <input type="checkbox" checked={auto} onChange={(e) => setAuto(e.target.checked)} className="size-4 accent-(--color-accent)" />
            Auto-refresh (15 s)
          </label>
          <Button size="sm" onClick={refresh} loading={refreshing}>Refresh</Button>
          <Link href="/chat" className="inline-flex h-8 items-center rounded-lg bg-linear-to-r from-accent to-accent-2 px-3 text-xs font-semibold text-bg hover:brightness-110">
            New chat
          </Link>
        </div>
      </header>

      {error && (
        <ErrorState
          title={data ? "Showing last known state; refresh failed" : "Could not load overview"}
          message={error.message}
          requestId={error.requestId}
          onRetry={refresh}
        />
      )}

      {loading && !data && <OverviewSkeleton />}
      {data && <OverviewBody state={data as OverviewStateExt} />}
    </div>
  );
}

function OverviewSkeleton() {
  return (
    <div role="status" aria-live="polite" className="space-y-4">
      <span className="sr-only">Loading overview…</span>
      <Skeleton className="h-24 w-full" />
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
        {Array.from({ length: 6 }, (_, i) => <Skeleton key={i} className="h-36" />)}
      </div>
    </div>
  );
}

function OverviewBody({ state }: { state: OverviewStateExt }) {
  const { system } = state;
  return (
    <>
      {(state.alerts.length > 0 || state.honesty_notes.length > 0) && (
        <section aria-label="Alerts and honesty notes" className="space-y-2">
          {state.alerts.map((a, i) => (
            <div key={i} role={a.severity === "critical" ? "alert" : "status"} className={cn("flex flex-wrap items-center gap-3 rounded-(--radius-card) border px-4 py-3 text-sm", a.severity === "critical" ? "border-danger/40 bg-danger/5" : a.severity === "warning" ? "border-warm/40 bg-warm/5" : "border-line bg-surface/40")}>
              <Badge tone={severityTone[a.severity]}>{a.severity}</Badge>
              <span className="min-w-0 flex-1 text-text">{a.message}</span>
              {a.href && a.href.startsWith("/") && <Link href={a.href} className="text-xs text-accent hover:underline">View</Link>}
            </div>
          ))}
          {state.honesty_notes.map((n, i) => (
            <p key={i} className="rounded-(--radius-card) border border-line bg-surface/40 px-4 py-3 text-sm text-muted">
              <span className="mr-2 text-xs font-medium uppercase tracking-wide text-warm">Note</span>{n}
            </p>
          ))}
        </section>
      )}

      <Card className="grid gap-4 bg-linear-to-br from-surface/80 to-bg-2/60 sm:grid-cols-2 lg:grid-cols-5">
        <Stat label="System" value={<Badge tone={system.status === "ok" ? "ok" : system.status === "degraded" ? "warm" : "danger"}>{system.status}</Badge>} />
        <Stat label="Version" value={system.version} mono />
        <Stat label="Environment" value={system.environment} />
        <Stat label="Uptime" value={formatUptime(system.uptime_seconds)} />
        <Stat label="Database" value={system.database} hint={system.database === "sqlite" ? "dev/test store" : undefined} />
      </Card>

      {state.unavailable.length > 0 && (
        <p className="text-xs text-muted">Sections not reported by the backend: <span className="font-mono">{state.unavailable.join(", ")}</span>. They are shown as unavailable below.</p>
      )}

      <Card>
        <CardHeader title="Aurora core" description="Every node is a direct readout of /overview/state. Motion appears only while the backend reports running work." />
        <CoreViz state={state} />
      </Card>

      <OptionalCards state={state} />

      <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
        <TasksCard state={state} />
        <ModelsCard state={state} />
        <UsageCard state={state} />
        <SecurityCard state={state} />
        <ComputeCard state={state} />
        <MemoryCard state={state} />
        <Section k="conversations" title="Conversations" state={state}>
          {(s) => (
            <Metrics rows={[["Total", formatNumber(s.total)], ["Last activity", s.last_activity_at ? formatRelative(s.last_activity_at) : "none yet"]]} />
          )}
        </Section>
        <Section k="audit" title="Audit chain" state={state}>
          {(s) => (
            <>
              <div className="mb-3">
                {s.chain_valid === null ? <Badge>not checked</Badge> : s.chain_valid ? <Badge tone="ok">chain valid</Badge> : <Badge tone="danger">chain invalid</Badge>}
              </div>
              <Metrics rows={[["Events", formatNumber(s.events_total)], ["Last event", s.last_event_at ? formatRelative(s.last_event_at) : "none yet"]]} />
            </>
          )}
        </Section>
        <Section k="integrations" title="Integrations" state={state}>
          {(s) => (
            <Metrics rows={[["Connected", formatNumber(s.connected)], ["Not configured", formatNumber(s.not_configured)], ["Unavailable", formatNumber(s.unavailable)], ["Degraded / error", formatNumber(s.degraded_or_error)]]} />
          )}
        </Section>
      </div>

      <RecentTasks state={state} />
      <Modules modules={state.modules} />
    </>
  );
}

function OptionalCards({ state }: { state: OverviewStateExt }) {
  const { agents, research, learning, simulation, knowledge_graph: kg } = state;
  const missing = [["Agents", agents], ["Research", research], ["Learning", learning], ["Simulation", simulation]].filter(([, v]) => v == null).map(([k]) => k as string);
  return (
    <section aria-label="Agents, research, learning and simulation" className="space-y-3">
      <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-4">
        {agents && (
          <Card>
            <CardHeader title="Agents" actions={<Link href="/agents" className="shrink-0 text-xs text-accent hover:underline">Open</Link>} />
            <Metrics rows={[["Running", formatNumber(agents.running)], ["Enabled / defined", `${formatNumber(agents.enabled)} / ${formatNumber(agents.defined)}`], ["Runs, 24 h", formatNumber(agents.runs_24h)], ["Failed, 24 h", formatNumber(agents.failed_24h)]]} />
            {agents.defined === 0 && <p className="mt-3 text-xs text-muted">No agents defined yet.</p>}
          </Card>
        )}
        {research && (
          <Card>
            <CardHeader title="Research" actions={<Link href="/research" className="shrink-0 text-xs text-accent hover:underline">Open</Link>} />
            <Metrics rows={[["Projects", formatNumber(research.projects)], ["Papers stored", formatNumber(research.papers)], ["Hypotheses", formatNumber(research.hypotheses)], ["Reports", formatNumber(research.reports)]]} />
            <p className="mt-3 text-xs text-muted">
              {research.aurora_generated_hypotheses > 0 && <>{formatNumber(research.aurora_generated_hypotheses)} hypotheses were generated by Aurora and are unvalidated. </>}
              {research.sources_live_verified > 0 ? `${formatNumber(research.sources_live_verified)} live source(s) verified.` : "Live scientific sources: not verified."}
            </p>
          </Card>
        )}
        {learning && (
          <Card>
            <CardHeader title="Learning" actions={<Link href="/learning" className="shrink-0 text-xs text-accent hover:underline">Open</Link>} />
            <Metrics rows={[["Active jobs", formatNumber(learning.active_jobs)], ["Jobs", formatNumber(learning.jobs)], ["Runs, 24 h", formatNumber(learning.runs_24h)], ["Failed, 24 h", formatNumber(learning.failed_24h)]]} />
            <p className="mt-3 text-xs text-muted">
              {formatNumber(learning.records_rejected_24h)} record(s) rejected in 24 h. {learning.last_run_at ? `Last run ${formatRelative(learning.last_run_at)}.` : "No run yet."} Stored records do not change model weights.
            </p>
          </Card>
        )}
        {simulation && (
          <Card>
            <CardHeader title="Simulation" actions={<Link href="/simulator" className="shrink-0 text-xs text-accent hover:underline">Open</Link>} />
            <div className="mb-3"><Badge tone="warm">simulation mode</Badge></div>
            <Metrics rows={[["Scenarios", formatNumber(simulation.scenarios)], ["Runs, 24 h", formatNumber(simulation.runs_24h)]]} />
            <p className="mt-3 text-xs text-muted">Results come from the built-in simulator, not from real-world measurements.</p>
          </Card>
        )}
      </div>
      {kg && (
        <Card>
          <CardHeader title="Memory and knowledge graph" actions={<Link href="/knowledge" className="shrink-0 text-xs text-accent hover:underline">Knowledge</Link>} />
          <Metrics rows={[["Memory records", state.memory ? formatNumber(state.memory.records) : "unavailable"], ["Graph entities", formatNumber(kg.entities)], ["Relationships", formatNumber(kg.relationships)], ...(state.memory?.duplicates_open != null ? [["Open duplicates", formatNumber(state.memory.duplicates_open)] as [string, string]] : []), ...(state.memory?.contradictions_open != null ? [["Open contradictions", formatNumber(state.memory.contradictions_open)] as [string, string]] : [])]} />
          {state.memory?.embedding_model && (
            <p className="mt-3 text-xs text-muted">Embeddings: <span className="font-mono">{state.memory.embedding_model}</span>{state.memory.neural_embeddings === false ? " (deterministic hashing, not a neural model)" : ""}.</p>
          )}
        </Card>
      )}
      {missing.length > 0 && (
        <UnavailableNote>Not loaded by this backend: {missing.join(", ")}. Nothing is shown for them rather than placeholder numbers.</UnavailableNote>
      )}
    </section>
  );
}

function Stat({ label, value, mono, hint }: { label: string; value: ReactNode; mono?: boolean; hint?: string }) {
  return (
    <div className="min-w-0">
      <p className="text-xs text-muted">{label}</p>
      <p className={cn("mt-1 truncate text-lg font-semibold tabular-nums text-text", mono && "font-mono text-base")}>{value}</p>
      {hint && <p className="text-xs text-muted">{hint}</p>}
    </div>
  );
}

function Metrics({ rows }: { rows: Array<[string, ReactNode]> }) {
  return (
    <dl className="grid grid-cols-2 gap-x-4 gap-y-3">
      {rows.map(([k, v]) => (
        <div key={k} className="min-w-0">
          <dt className="text-xs text-muted">{k}</dt>
          <dd className="mt-0.5 truncate text-xl font-semibold tabular-nums text-text">{v}</dd>
        </div>
      ))}
    </dl>
  );
}

function CardLink({ k }: { k: SectionKey }) {
  const l = SECTION_LINKS[k];
  return <Link href={l.href} className="shrink-0 text-xs text-accent hover:underline">{l.label}</Link>;
}

/** Generic section card: renders unavailable honestly when the backend returned null. */
function Section<K extends SectionKey>({ k, title, state, children, description }: { k: K; title: string; state: OverviewState; description?: string; children: (s: NonNullable<OverviewState[K]>) => ReactNode }) {
  const s = state[k] as OverviewState[K];
  return (
    <Card>
      <CardHeader title={title} description={description} actions={<CardLink k={k} />} />
      {s == null ? <UnavailableNote>The backend did not report this section.</UnavailableNote> : children(s as NonNullable<OverviewState[K]>)}
    </Card>
  );
}

function TasksCard({ state }: { state: OverviewState }) {
  return (
    <Section k="tasks" title="Tasks" state={state}>
      {(s) => {
        const counts = orderedStatusCounts(s.counts_by_status);
        return (
          <>
            <Metrics rows={[["Running", formatNumber(s.running)], ["Total", formatNumber(counts.reduce((a, [, n]) => a + n, 0))]]} />
            {counts.length === 0 ? (
              <p className="mt-3 text-sm text-muted">No tasks submitted yet.</p>
            ) : (
              <ul className="mt-4 flex flex-wrap gap-1.5" aria-label="Tasks by status">
                {counts.map(([status, n]) => (
                  <li key={status}><Badge tone={status === "failed" ? "danger" : status === "running" ? "accent" : "neutral"}>{status} {formatNumber(n)}</Badge></li>
                ))}
              </ul>
            )}
          </>
        );
      }}
    </Section>
  );
}

function ModelsCard({ state }: { state: OverviewState }) {
  return (
    <Section k="models" title="Model gateway" state={state}>
      {(s) => (
        <>
          {s.simulated_only && (
            <p className="mb-3 rounded-md border border-warm/40 bg-warm/5 px-3 py-2 text-xs text-warm">
              Only the deterministic local fallback is usable. Replies are simulated, not from an LLM.
            </p>
          )}
          <Metrics rows={[["Providers healthy", `${formatNumber(s.providers_healthy)} / ${formatNumber(s.providers_total)}`], ["Models enabled", formatNumber(s.models_enabled)], ["Open circuits", formatNumber(s.circuits_open)]]} />
        </>
      )}
    </Section>
  );
}

function UsageCard({ state }: { state: OverviewState }) {
  const budgets = state.budgets;
  return (
    <Section k="usage_24h" title="Usage, last 24 h" state={state}>
      {(s) => (
        <>
          <Metrics rows={[["Requests", formatNumber(s.requests)], ["Tokens (some estimated)", formatNumber(s.tokens)], ["Cost (unpriced models count as $0)", formatUsd(s.cost_usd)], ["Errors", formatNumber(s.errors)]]} />
          {s.simulated_requests > 0 && <p className="mt-3 text-xs text-warm">{formatNumber(s.simulated_requests)} of {formatNumber(s.requests)} requests were simulated (local fallback).</p>}
          <p className="mt-3 border-t border-line pt-3 text-xs text-muted">
            {budgets
              ? <>Today: {formatNumber(budgets.tokens_used_today)} tokens, {formatUsd(budgets.cost_usd_today)}. {budgets.budgets_at_risk > 0 ? <span className="text-warm">{budgets.budgets_at_risk} budget(s) at 80% or more of a hard limit.</span> : "No budgets near their limit."}</>
              : "Budget figures unavailable."}
          </p>
        </>
      )}
    </Section>
  );
}

function SecurityCard({ state }: { state: OverviewState }) {
  return (
    <Section k="security" title="Security" state={state}>
      {(s) => (
        <>
          <div className="mb-3">{s.stop_active ? <Badge tone="danger">STOP engaged</Badge> : <Badge tone="ok">STOP released</Badge>}</div>
          <Metrics rows={[["Pending approvals", formatNumber(s.pending_approvals)], ["Blocked, 24 h", formatNumber(s.blocked_24h)], ["Findings, 24 h", formatNumber(s.findings_24h)]]} />
        </>
      )}
    </Section>
  );
}

function ComputeCard({ state }: { state: OverviewState }) {
  return (
    <Section k="compute" title="Compute" state={state}>
      {(s) => (
        <>
          <Metrics rows={[["CPU", `${s.cpu_percent.toFixed(0)}%`], ["RAM", `${s.ram_percent.toFixed(0)}%`], ["Accelerator", s.accelerator], ["Active leases", formatNumber(s.active_leases)]]} />
          <p className="mt-3 text-xs text-muted">Cloud compute: {s.cloud_enabled ? "enabled in settings (no executor exists in Phase 1)" : "disabled"}.</p>
        </>
      )}
    </Section>
  );
}

function MemoryCard({ state }: { state: OverviewState }) {
  return (
    <Section k="memory" title="Memory" state={state} description="Stored records. Saving memory does not change model weights.">
      {(s) => <Metrics rows={[["Records", formatNumber(s.records)], ["Unverified", formatNumber(s.unverified)], ["Quarantined", formatNumber(s.quarantined)]]} />}
    </Section>
  );
}

function RecentTasks({ state }: { state: OverviewState }) {
  const t = state.tasks;
  return (
    <Card>
      <CardHeader title="Recent tasks" actions={<CardLink k="tasks" />} />
      {t == null ? (
        <UnavailableNote>Task data was not reported by the backend.</UnavailableNote>
      ) : t.recent.length === 0 ? (
        <EmptyState title="No tasks yet" description="Tasks you or the system submit will appear here with live status." action={<Link href="/task-history" className="text-sm text-accent hover:underline">Go to task history</Link>} />
      ) : (
        <ul className="divide-y divide-line">
          {t.recent.map((r) => (
            <li key={r.id}>
              <Link href={`/task-history?task=${encodeURIComponent(r.id)}`} className="flex flex-wrap items-center gap-x-3 gap-y-1 py-2.5 hover:bg-white/4 sm:px-2">
                <span className="min-w-0 flex-1 truncate text-sm text-text">{r.title}</span>
                <span className="font-mono text-xs text-muted">{r.kind}</span>
                <Badge tone={r.status === "failed" ? "danger" : r.status === "running" ? "accent" : r.status === "succeeded" ? "ok" : "neutral"}>{r.status}</Badge>
                <span className="w-16 text-right text-xs text-muted">{formatRelative(r.updated_at)}</span>
              </Link>
            </li>
          ))}
        </ul>
      )}
    </Card>
  );
}

function Modules({ modules }: { modules: ModuleStatusOut[] }) {
  const groups = groupModules(modules);
  return (
    <Card>
      <CardHeader title="Module maturity" description="What exists today versus what is only planned. Planned and research modules have no implementation." />
      {groups.length === 0 ? (
        <EmptyState title="No modules reported" />
      ) : (
        <div className="space-y-5">
          {groups.map((g) => (
            <section key={g.maturity} aria-label={`${g.maturity} modules`}>
              <h3 className="mb-2 flex items-center gap-2 text-xs font-medium uppercase tracking-wide text-muted">
                <Badge tone={maturityTone[g.maturity]}>{g.maturity}</Badge><span>{g.items.length}</span>
              </h3>
              <ul className="grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
                {g.items.map((m) => (
                  <li key={m.name} className="rounded-lg border border-line bg-bg-2/50 px-3 py-2">
                    <div className="flex items-center justify-between gap-2">
                      <span className="truncate text-sm text-text">{m.label}</span>
                      <Badge tone={activityTone[m.status]}>{m.status}</Badge>
                    </div>
                    {m.detail && <p className="mt-1 text-xs text-muted">{m.detail}</p>}
                  </li>
                ))}
              </ul>
            </section>
          ))}
        </div>
      )}
    </Card>
  );
}
