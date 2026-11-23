"use client";

import { useEffect, useState } from "react";
import { Badge, Button } from "@/components/ui";
import { SimulatedBadge } from "@/components/shell/SimulatedBadge";
import { isTerminalTaskStatus, taskSimulation, type TaskOut, type TaskStatus, type TaskStepOut } from "@/lib/api/types";
import { chatApi, errorInfo } from "./api";

interface Live {
  status: TaskStatus;
  progress: number;
  message: string | null;
  steps: Map<number, { name: string; status: string; detail?: string }>;
  result: Record<string, unknown> | null;
  error: string | null;
}

function fromTask(t: TaskOut): Live {
  return { status: t.status, progress: t.progress, message: null, steps: new Map(), result: t.result, error: t.error };
}

/** Live progress for one background task, driven only by real task events (SSE). */
export function TaskPanel({ task, onClose }: { task: TaskOut; onClose: () => void }) {
  const [live, setLive] = useState<Live>(() => fromTask(task));
  const [streamError, setStreamError] = useState<string | null>(null);
  const [cancelError, setCancelError] = useState<string | null>(null);

  useEffect(() => {
    const ctl = new AbortController();
    setLive(fromTask(task));
    setStreamError(null);
    (async () => {
      try {
        for await (const ev of chatApi.taskEvents(task.id, ctl.signal)) {
          setLive((s) => {
            const n: Live = { ...s, steps: new Map(s.steps) };
            if (ev.type === "status") n.status = ev.data.status;
            else if (ev.type === "progress") {
              n.progress = ev.data.progress;
              n.message = ev.data.message ?? n.message;
            } else if (ev.type === "step") n.steps.set(ev.data.index, { name: ev.data.name, status: ev.data.status, detail: ev.data.detail });
            else if (ev.type === "result") n.result = ev.data;
            else if (ev.type === "error") n.error = ev.data.message;
            return n;
          });
          if (ev.type === "end") return;
        }
      } catch (e) {
        if (!(e instanceof DOMException && e.name === "AbortError")) setStreamError(errorInfo(e).message);
      }
    })();
    return () => ctl.abort();
  }, [task]);

  const terminal = isTerminalTaskStatus(live.status);
  const steps: [number, TaskStepOut["name"], string, string | undefined][] = [...live.steps.entries()]
    .sort((a, b) => a[0] - b[0])
    .map(([i, s]) => [i, s.name, s.status, s.detail]);
  const pct = Math.round(Math.min(1, Math.max(0, live.progress)) * 100);
  const text = live.result && typeof live.result["text"] === "string" ? (live.result["text"] as string) : null;

  const sim = taskSimulation(live.result as TaskOut["result"]);

  return (
    <section aria-label="Task progress" className="border-t border-line bg-bg-2/80 px-4 py-3">
      <div className="flex flex-wrap items-center gap-2">
        <span className="min-w-0 flex-1 truncate text-sm font-medium">{task.title}</span>
        {sim.simulated && <SimulatedBadge label={sim.label ?? "simulated"} />}
        <Badge tone={live.status === "succeeded" ? "ok" : live.status === "failed" ? "danger" : live.status === "cancelled" ? "warm" : "accent"}>{live.status}</Badge>
        {!terminal && (
          <Button
            size="sm"
            onClick={() => {
              setCancelError(null);
              chatApi.cancelTask(task.id).catch((e) => setCancelError(errorInfo(e).message));
            }}
          >
            Cancel task
          </Button>
        )}
        <Button size="sm" variant="ghost" onClick={onClose}>
          Dismiss
        </Button>
      </div>
      <div className="mt-2 h-1.5 overflow-hidden rounded-full bg-white/8" role="progressbar" aria-valuemin={0} aria-valuemax={100} aria-valuenow={pct} aria-label="Task progress">
        <div className="h-full rounded-full bg-linear-to-r from-accent to-accent-2 transition-[width]" style={{ width: `${pct}%` }} />
      </div>
      <p className="mt-1 text-xs text-muted">{pct}%{live.message ? ` · ${live.message}` : ""}</p>
      {steps.length > 0 && (
        <ol className="mt-1 space-y-0.5 text-xs text-muted">
          {steps.map(([i, name, status, detail]) => (
            <li key={i}>{name}: {status}{detail ? ` (${detail})` : ""}</li>
          ))}
        </ol>
      )}
      {live.error && <p role="alert" className="mt-1 text-xs text-danger">{live.error}</p>}
      {streamError && <p role="alert" className="mt-1 text-xs text-warm">Live updates interrupted: {streamError}</p>}
      {cancelError && <p role="alert" className="mt-1 text-xs text-danger">{cancelError}</p>}
      {text && <pre className="mt-2 max-h-48 overflow-auto whitespace-pre-wrap rounded-lg border border-line bg-bg p-3 text-xs">{text}</pre>}
      {live.result && !text && <pre className="mt-2 max-h-48 overflow-auto rounded-lg border border-line bg-bg p-3 font-mono text-xs">{JSON.stringify(live.result, null, 2)}</pre>}
    </section>
  );
}
