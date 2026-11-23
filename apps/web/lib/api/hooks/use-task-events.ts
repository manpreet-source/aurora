"use client";

import { useEffect, useState } from "react";
import { api } from "../endpoints";
import { isAbortError } from "../errors";
import type { TaskStatus, TaskStreamEvent } from "../types";

export interface TaskEventsState {
  events: Array<{ seq: number | null; event: TaskStreamEvent }>;
  status: TaskStatus | null;
  progress: number | null;
  connection: "idle" | "connecting" | "live" | "reconnecting" | "ended" | "error";
  error: unknown;
}

const INITIAL: TaskEventsState = { events: [], status: null, progress: null, connection: "idle", error: null };
const MAX_EVENTS = 1000;

/** Live task events over SSE (Last-Event-ID resume, no reconnect after `end`). Aborts on unmount/id change. */
export function useTaskEvents(taskId: string | null | undefined, opts: { enabled?: boolean } = {}): TaskEventsState {
  const enabled = opts.enabled ?? true;
  const [state, setState] = useState<TaskEventsState>(INITIAL);

  useEffect(() => {
    if (!taskId || !enabled) {
      setState(INITIAL);
      return;
    }
    const ctrl = new AbortController();
    setState({ ...INITIAL, connection: "connecting" });
    (async () => {
      try {
        for await (const { event, id } of api.tasks.stream(taskId, {
          signal: ctrl.signal,
          onReconnect: () => setState((s) => ({ ...s, connection: "reconnecting" })),
        })) {
          setState((s) => {
            const events = [...s.events, { seq: id ? Number(id) : null, event }].slice(-MAX_EVENTS);
            let { status, progress } = s;
            if (event.type === "status") status = event.data.status;
            if (event.type === "progress") progress = event.data.progress;
            return { events, status, progress, error: null, connection: "live" };
          });
        }
        setState((s) => ({ ...s, connection: "ended" })); // generator only completes after the terminal `end` event
      } catch (e) {
        if (isAbortError(e) || ctrl.signal.aborted) return;
        setState((s) => ({ ...s, connection: "error", error: e }));
      }
    })();
    return () => ctrl.abort();
  }, [taskId, enabled]);

  return state;
}
