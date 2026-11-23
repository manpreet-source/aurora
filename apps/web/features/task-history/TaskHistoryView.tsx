"use client";
import { useCallback, useEffect, useRef, useState } from "react";
import { Button, Card, EmptyState, Input, LoadingState, Table, TBody, Td, Th, THead, Tr, useToast } from "@/components/ui";
import { api } from "@/lib/api/endpoints";
import { isAbortError } from "@/lib/api/errors";
import type { TaskKindOut, TaskOut, TaskStats, TaskStatus } from "@/lib/api/types";
import { formatNumber, formatPercent, formatRelative, formatDuration } from "@/lib/format";
import { NewTaskDialog } from "./NewTaskDialog";
import { TaskDetailPanel } from "./TaskDetailPanel";
import { ApiErrorState, ProgressBar, StatusBadge } from "./shared";
import { ALL_STATUSES, durationMs, isActive, mergeById, statusLabel } from "./logic";

const PAGE = 25;
const POLL_MS = 5000;

export function TaskHistoryView() {
  // ToastProvider is supplied by AppShell; a nested one would duplicate the "Notifications" landmark.
  return <Inner />;
}

function Inner() {
  const { toast } = useToast();
  const [items, setItems] = useState<TaskOut[]>([]);
  const [cursor, setCursor] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [loadingMore, setLoadingMore] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [status, setStatus] = useState<TaskStatus | "">("");
  const [kind, setKind] = useState("");
  const [qInput, setQInput] = useState("");
  const [q, setQ] = useState("");
  const [selected, setSelected] = useState<string | null>(null);
  const [stats, setStats] = useState<TaskStats | null>(null);
  const [statsError, setStatsError] = useState<unknown>(null);
  const [kinds, setKinds] = useState<TaskKindOut[]>([]);
  const [kindsError, setKindsError] = useState<unknown>(null);
  const [showNew, setShowNew] = useState(false);
  const [nowTick, setNowTick] = useState(() => Date.now());
  const itemsRef = useRef(items);
  useEffect(() => { itemsRef.current = items; });

  // debounce search
  useEffect(() => {
    const h = setTimeout(() => setQ(qInput.trim()), 300);
    return () => clearTimeout(h);
  }, [qInput]);

  const query = useCallback(() => ({ limit: PAGE, status: status || undefined, kind: kind || undefined, q: q || undefined }), [status, kind, q]);

  const loadStats = useCallback((signal?: AbortSignal) => {
    api.tasks.stats(signal).then((s) => { setStats(s); setStatsError(null); }).catch((e) => { if (!isAbortError(e)) setStatsError(e); });
  }, []);

  // initial/filter load
  const [nonce, setNonce] = useState(0);
  useEffect(() => {
    const ctrl = new AbortController();
    setLoading(true); setError(null);
    api.tasks.list(query(), ctrl.signal)
      .then((p) => { setItems(p.items); setCursor(p.next_cursor); setLoading(false); })
      .catch((e) => { if (!isAbortError(e)) { setError(e); setLoading(false); } });
    return () => ctrl.abort();
  }, [query, nonce]);

  useEffect(() => {
    const ctrl = new AbortController();
    loadStats(ctrl.signal);
    api.tasks.kinds(ctrl.signal).then(setKinds).catch((e) => { if (!isAbortError(e)) setKindsError(e); });
    return () => ctrl.abort();
  }, [loadStats]);

  // Background refresh of the first page while anything is active (visible tab only).
  const anyActive = items.some((t) => isActive(t.status));
  useEffect(() => {
    if (!anyActive) return;
    const ctrl = new AbortController();
    const h = setInterval(() => {
      setNowTick(Date.now());
      if (document.hidden) return;
      api.tasks.list(query(), ctrl.signal).then((p) => {
        const fresh = new Map(p.items.map((t) => [t.id, t]));
        const known = new Set(itemsRef.current.map((t) => t.id));
        setItems((cur) => [...p.items.filter((t) => !known.has(t.id)), ...cur.map((t) => fresh.get(t.id) ?? t)]);
        loadStats(ctrl.signal);
      }).catch((e) => { if (!isAbortError(e)) toast(`Auto-refresh failed: ${e instanceof Error ? e.message : "error"}`, "error"); });
    }, POLL_MS);
    return () => { clearInterval(h); ctrl.abort(); };
  }, [anyActive, query, loadStats, toast]);

  async function loadMore() {
    if (!cursor) return;
    setLoadingMore(true);
    try {
      const p = await api.tasks.list({ ...query(), cursor });
      setItems((cur) => mergeById(cur, p.items));
      setCursor(p.next_cursor);
    } catch (e) {
      toast(`Could not load more: ${e instanceof Error ? e.message : "error"}`, "error");
    } finally {
      setLoadingMore(false);
    }
  }

  const onChanged = useCallback((t: TaskOut) => {
    setItems((cur) => cur.map((x) => (x.id === t.id ? t : x)));
    api.tasks.stats().then(setStats).catch(() => undefined);
  }, []);

  const filtered = status !== "" || kind !== "" || q !== "";
  const clearFilters = () => { setStatus(""); setKind(""); setQInput(""); setQ(""); };
  const selectCls = "h-10 rounded-lg border border-line-strong bg-bg-2 px-3 text-sm text-text";

  return (
    <div className="mx-auto w-full max-w-7xl space-y-6 px-4 py-6 sm:px-6">
      <header className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight">Task history</h1>
          <p className="mt-1 max-w-2xl text-sm text-muted">
            Every task submitted to the workflow engine, with live progress, steps and events. Runs are durable in the database; cancellation is cooperative and takes effect between steps.
          </p>
        </div>
        <Button variant="primary" onClick={() => setShowNew(true)} disabled={kinds.length === 0} title={kinds.length === 0 ? "No task kinds are available" : undefined}>
          Submit task
        </Button>
      </header>

      <section aria-label="Task statistics" className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        {statsError != null ? (
          <div className="col-span-full"><ApiErrorState error={statsError} title="Statistics unavailable" onRetry={() => loadStats()} /></div>
        ) : (
          <>
            <Stat label="Active" value={stats ? formatNumber((stats.counts_by_status.running ?? 0) + (stats.counts_by_status.queued ?? 0)) : null} />
            <Stat label="Failed" value={stats ? formatNumber(stats.counts_by_status.failed ?? 0) : null} />
            <Stat label="Success rate, 7 days" value={stats ? formatPercent(stats.success_rate_7d) : null} note={stats && stats.success_rate_7d == null ? "No finished tasks yet" : undefined} />
            <Stat label="Average duration" value={stats ? (stats.avg_duration_seconds == null ? "—" : formatDuration(stats.avg_duration_seconds * 1000)) : null} />
          </>
        )}
      </section>

      <form role="search" aria-label="Filter tasks" onSubmit={(e) => { e.preventDefault(); setQ(qInput.trim()); }} className="flex flex-wrap items-center gap-2">
        <Input type="search" aria-label="Search tasks by title" placeholder="Search tasks" value={qInput} onChange={(e) => setQInput(e.target.value)} className="w-full sm:w-64" />
        <select aria-label="Filter by status" value={status} onChange={(e) => setStatus(e.target.value as TaskStatus | "")} className={selectCls}>
          <option value="">All statuses</option>
          {ALL_STATUSES.map((s) => <option key={s} value={s}>{statusLabel(s)}</option>)}
        </select>
        <select aria-label="Filter by kind" value={kind} onChange={(e) => setKind(e.target.value)} className={selectCls}>
          <option value="">All kinds</option>
          {kinds.map((k) => <option key={k.kind} value={k.kind}>{k.kind}</option>)}
        </select>
        {filtered && <Button variant="ghost" onClick={clearFilters}>Clear filters</Button>}
        <Button variant="secondary" onClick={() => { setNonce((n) => n + 1); loadStats(); }}>Refresh</Button>
      </form>
      {kindsError != null && <p className="text-xs text-warm">Task kinds could not be loaded, so the kind filter and Submit are unavailable.</p>}

      <div className={selected ? "grid gap-6 xl:grid-cols-[minmax(0,1fr)_28rem]" : ""}>
        <section aria-label="Tasks" aria-busy={loading}>
          {loading ? (
            <LoadingState label="Loading tasks" lines={6} />
          ) : error != null ? (
            <ApiErrorState error={error} title="Could not load tasks" onRetry={() => setNonce((n) => n + 1)} />
          ) : items.length === 0 ? (
            <EmptyState
              title={filtered ? "No tasks match these filters" : "No tasks yet"}
              description={filtered ? "Try a different status, kind or search term." : "Submitted tasks appear here with their progress and results."}
              action={filtered ? <Button onClick={clearFilters}>Clear filters</Button> : kinds.length > 0 ? <Button variant="primary" onClick={() => setShowNew(true)}>Submit task</Button> : undefined}
            />
          ) : (
            <div className="space-y-3">
              <Table caption="Task history">
                <THead>
                  <tr><Th>Task</Th><Th>Status</Th><Th className="hidden md:table-cell">Progress</Th><Th className="hidden lg:table-cell">Duration</Th><Th>Created</Th></tr>
                </THead>
                <TBody>
                  {items.map((t) => (
                    <Tr key={t.id} className={t.id === selected ? "bg-accent/5" : undefined}>
                      <Td className="max-w-[18rem]">
                        <button type="button" onClick={() => setSelected(t.id)} aria-pressed={t.id === selected} className="block max-w-full truncate text-left font-medium text-text hover:text-accent">
                          {t.title}
                        </button>
                        <span className="block truncate font-mono text-xs text-muted">{t.kind}</span>
                      </Td>
                      <Td><StatusBadge status={t.status} /></Td>
                      <Td className="hidden w-40 md:table-cell"><ProgressBar value={t.progress} label={`Progress of ${t.title}`} /></Td>
                      <Td className="hidden tabular-nums text-muted lg:table-cell">{formatDuration(durationMs(t.started_at, t.finished_at, nowTick))}</Td>
                      <Td className="whitespace-nowrap text-muted"><time dateTime={t.created_at}>{formatRelative(t.created_at)}</time></Td>
                    </Tr>
                  ))}
                </TBody>
              </Table>
              <div className="flex items-center justify-between text-xs text-muted">
                <span>{items.length} task{items.length === 1 ? "" : "s"} loaded{cursor ? "" : " (end of list)"}</span>
                {cursor && <Button size="sm" onClick={loadMore} loading={loadingMore}>Load more</Button>}
              </div>
            </div>
          )}
        </section>
        {selected && <TaskDetailPanel key={selected} taskId={selected} onClose={() => setSelected(null)} onChanged={onChanged} />}
      </div>

      <NewTaskDialog
        open={showNew}
        kinds={kinds}
        onClose={() => setShowNew(false)}
        onCreated={(t) => {
          toast("Task submitted.", "ok");
          setItems((cur) => mergeById([t], cur));
          setSelected(t.id);
          loadStats();
        }}
      />
    </div>
  );
}

function Stat({ label, value, note }: { label: string; value: string | null; note?: string }) {
  return (
    <Card className="p-4">
      <p className="text-xs text-muted">{label}</p>
      {value === null ? <div aria-hidden className="mt-2 h-7 w-16 animate-aurora-pulse rounded bg-white/8" /> : <p className="mt-1 text-2xl font-semibold tabular-nums">{value}</p>}
      {note && <p className="mt-1 text-xs text-muted">{note}</p>}
    </Card>
  );
}
