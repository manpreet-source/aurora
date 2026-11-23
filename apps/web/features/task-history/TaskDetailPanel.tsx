"use client";
import { useCallback, useEffect, useRef, useState } from "react";
import { Badge, Button, Card, CardHeader, EmptyState, LoadingState, useToast } from "@/components/ui";
import { api } from "@/lib/api/endpoints";
import { isAbortError } from "@/lib/api/errors";
import { SimulatedBadge } from "@/components/shell/SimulatedBadge";
import { taskSimulation, type TaskDetail, type TaskOut } from "@/lib/api/types";
import { formatDateTime, formatDuration } from "@/lib/format";
import { ApiErrorState, ProgressBar, StatusBadge, errMessage } from "./shared";
import { applyStreamEvent, canCancel, canResume, durationMs, eventToLog, isActive, storedEventToLog, type LogLine } from "./logic";

const MAX_LOG = 500;

function mergeLogs(prev: LogLine[], add: LogLine[]): LogLine[] {
  const seen = new Set(prev.map((l) => l.key));
  const out = [...prev, ...add.filter((l) => !seen.has(l.key))];
  return out.length > MAX_LOG ? out.slice(out.length - MAX_LOG) : out;
}

export function TaskDetailPanel({ taskId, onClose, onChanged }: { taskId: string; onClose: () => void; onChanged: (t: TaskOut) => void }) {
  const { toast } = useToast();
  const [task, setTask] = useState<TaskDetail | null>(null);
  const [logs, setLogs] = useState<LogLine[]>([]);
  const [error, setError] = useState<unknown>(null);
  const [loading, setLoading] = useState(true);
  const [streamNote, setStreamNote] = useState<string | null>(null);
  const [busy, setBusy] = useState<"cancel" | "resume" | null>(null);
  const [liveNonce, setLiveNonce] = useState(0);
  const [nowTick, setNowTick] = useState(() => Date.now());
  const changed = useRef(onChanged);
  useEffect(() => { changed.current = onChanged; });

  // Load detail + stored events when the selection changes.
  useEffect(() => {
    const ctrl = new AbortController();
    setLoading(true); setError(null); setTask(null); setLogs([]); setStreamNote(null);
    Promise.all([api.tasks.get(taskId, ctrl.signal), api.tasks.events(taskId, { after_seq: 0, limit: 200 }, ctrl.signal)])
      .then(([t, evs]) => {
        setTask(t);
        setLogs(mergeLogs([], evs.map(storedEventToLog).filter((l): l is LogLine => l !== null)));
        setLoading(false);
      })
      .catch((e) => { if (!isAbortError(e)) { setError(e); setLoading(false); } });
    return () => ctrl.abort();
  }, [taskId]);

  const active = task ? isActive(task.status) : false;
  const loaded = task !== null;

  // Live stream while the task can still change.
  useEffect(() => {
    if (!loaded || !active) return;
    const ctrl = new AbortController();
    setStreamNote(null);
    (async () => {
      try {
        for await (const { event, id } of api.tasks.stream(taskId, {
          signal: ctrl.signal,
          onReconnect: (n) => setStreamNote(`Connection lost. Reconnecting (attempt ${n})…`),
        })) {
          setStreamNote(null);
          const line = eventToLog(event.type, event.data as Record<string, unknown>, new Date().toISOString(), id ? `s${id}` : `l${Math.random()}`);
          if (line) setLogs((p) => mergeLogs(p, [line]));
          if (event.type === "end") {
            const fresh = await api.tasks.get(taskId, ctrl.signal);
            setTask(fresh);
            changed.current(fresh);
            return;
          }
          setTask((t) => (t ? applyStreamEvent(t, event) : t));
        }
      } catch (e) {
        if (!isAbortError(e)) setStreamNote(`Live updates stopped: ${errMessage(e)}`);
      }
    })();
    return () => ctrl.abort();
  }, [taskId, loaded, active, liveNonce]);

  // Tick for the running-duration display.
  useEffect(() => {
    if (!active) return;
    const h = setInterval(() => setNowTick(Date.now()), 1000);
    return () => clearInterval(h);
  }, [active]);

  const act = useCallback(async (kind: "cancel" | "resume") => {
    setBusy(kind);
    try {
      const out = kind === "cancel" ? await api.tasks.cancel(taskId) : await api.tasks.resume(taskId);
      setTask((t) => (t ? { ...t, ...out } : t));
      changed.current(out);
      toast(kind === "cancel" ? "Cancellation requested. It takes effect between steps." : "Task resumed from its checkpoint.", "ok");
      setLiveNonce((n) => n + 1);
    } catch (e) {
      toast(`${kind === "cancel" ? "Cancel" : "Resume"} failed: ${errMessage(e)}`, "error");
    } finally {
      setBusy(null);
    }
  }, [taskId, toast]);

  return (
    <Card aria-label="Task detail" className="space-y-5">
      <CardHeader
        title={task?.title ?? "Task detail"}
        description={task ? <span className="font-mono">{task.id}</span> : undefined}
        actions={<Button size="sm" variant="ghost" onClick={onClose} aria-label="Close task detail">Close</Button>}
      />
      {loading && <LoadingState label="Loading task" lines={5} />}
      {!loading && error != null && <ApiErrorState error={error} title="Could not load this task" />}
      {task && (
        <>
          <div className="flex flex-wrap items-center gap-2">
            <StatusBadge status={task.status} />
            <Badge>{task.kind}</Badge>
            <Badge>attempt {task.attempt}</Badge>
            <div className="ml-auto flex gap-2">
              {canCancel(task.status) && <Button size="sm" variant="danger" loading={busy === "cancel"} disabled={busy !== null} onClick={() => act("cancel")}>Cancel</Button>}
              {canResume(task.status) && <Button size="sm" variant="primary" loading={busy === "resume"} disabled={busy !== null} onClick={() => act("resume")}>Resume</Button>}
            </div>
          </div>
          <ProgressBar value={task.progress} label="Task progress" />
          {streamNote && (
            <p role="status" className="flex flex-wrap items-center gap-2 text-xs text-warm">
              {streamNote}
              {!streamNote.startsWith("Connection lost") && <Button size="sm" variant="secondary" onClick={() => setLiveNonce((n) => n + 1)}>Reconnect</Button>}
            </p>
          )}
          <dl className="grid grid-cols-2 gap-x-4 gap-y-3 text-xs">
            {([
              ["Created", formatDateTime(task.created_at)],
              ["Started", formatDateTime(task.started_at)],
              ["Finished", formatDateTime(task.finished_at)],
              ["Duration", formatDuration(durationMs(task.started_at, task.finished_at, nowTick))],
              ["Priority", String(task.priority)],
            ] as const).map(([k, v]) => (
              <div key={k}><dt className="text-muted">{k}</dt><dd className="mt-0.5 tabular-nums text-text">{v}</dd></div>
            ))}
          </dl>
          {task.error && (
            <div role="alert" className="rounded-lg border border-danger/30 bg-danger/5 p-3 text-sm">
              <p className="font-medium text-danger">Error</p>
              <p className="mt-1 whitespace-pre-wrap break-words text-muted">{task.error}</p>
            </div>
          )}
          <section aria-labelledby="steps-h">
            <h3 id="steps-h" className="mb-2 text-xs font-semibold uppercase tracking-wide text-muted">Steps</h3>
            {task.steps.length === 0 ? (
              <p className="text-sm text-muted">No steps recorded{active ? " yet" : " for this task"}.</p>
            ) : (
              <ol className="space-y-1.5">
                {task.steps.map((s) => (
                  <li key={s.index} className="flex items-start gap-3 rounded-lg border border-line px-3 py-2 text-sm">
                    <span className="w-5 shrink-0 text-xs tabular-nums text-muted">{s.index + 1}</span>
                    <div className="min-w-0 flex-1">
                      <p className="truncate text-text">{s.name}</p>
                      {s.detail && <p className="break-words text-xs text-muted">{s.detail}</p>}
                    </div>
                    <StatusBadge status={s.status} />
                  </li>
                ))}
              </ol>
            )}
          </section>
          <section aria-labelledby="events-h">
            <h3 id="events-h" className="mb-2 text-xs font-semibold uppercase tracking-wide text-muted">Event log</h3>
            {logs.length === 0 ? (
              <EmptyState title="No events yet" description={active ? "Events appear here as the task runs." : "This task recorded no log events."} />
            ) : (
              <ol className="max-h-64 space-y-1 overflow-y-auto rounded-lg border border-line bg-bg-2 p-3 font-mono text-xs" tabIndex={0} aria-label="Event log entries">
                {logs.map((l) => (
                  <li key={l.key} className="flex gap-2">
                    <span className="shrink-0 text-muted">{l.ts ? new Date(l.ts).toLocaleTimeString() : ""}</span>
                    <span className={l.level === "error" ? "text-danger" : l.level === "warn" || l.level === "warning" ? "text-warm" : "text-text"}>{l.message}</span>
                  </li>
                ))}
              </ol>
            )}
          </section>
          <JsonBlock title="Input" value={task.input} />
          {task.result && taskSimulation(task.result).simulated && <SimulatedBadge label={taskSimulation(task.result).label ?? "simulated"} />}
          {task.result && <JsonBlock title="Result" value={task.result} />}
        </>
      )}
    </Card>
  );
}

function JsonBlock({ title, value }: { title: string; value: unknown }) {
  return (
    <details className="group rounded-lg border border-line">
      <summary className="cursor-pointer px-3 py-2 text-xs font-semibold uppercase tracking-wide text-muted">{title}</summary>
      <pre className="max-h-64 overflow-auto border-t border-line p-3 text-xs text-text">{JSON.stringify(value, null, 2)}</pre>
    </details>
  );
}
