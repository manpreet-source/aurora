"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import {
  shellRequest,
  ShellApiError,
  type ShellApproval,
  type ShellMe,
  type ShellModels,
  type ShellPage,
  type ShellStop,
  type ShellTask,
} from "./shell-api";

export interface Section<T> {
  data: T | null;
  /** null while loading the first time and on success. */
  error: ShellApiError | Error | null;
  loaded: boolean;
}

export interface ShellData {
  me: Section<ShellMe>;
  stop: Section<ShellStop>;
  approvals: Section<ShellApproval[]>;
  tasks: Section<ShellTask[]>;
  models: Section<ShellModels | null>;
  refresh: () => void;
}

const POLL_MS = 15_000;
const empty = <T,>(): Section<T> => ({ data: null, error: null, loaded: false });

function settle<T>(r: PromiseSettledResult<T>): Section<T> {
  return r.status === "fulfilled"
    ? { data: r.value, error: null, loaded: true }
    : { data: null, error: r.reason instanceof Error ? r.reason : new Error(String(r.reason)), loaded: true };
}

/** Polls real API state for the shell. Pauses while the tab is hidden. Each section fails independently. */
export function useShellData(): ShellData {
  const [state, setState] = useState<Omit<ShellData, "refresh">>({
    me: empty(),
    stop: empty(),
    approvals: empty(),
    tasks: empty(),
    models: empty(),
  });
  const abort = useRef<AbortController | null>(null);

  const load = useCallback(async () => {
    abort.current?.abort();
    const ac = new AbortController();
    abort.current = ac;
    const signal = ac.signal;
    const [me, stop, approvals, running, waiting, overview] = await Promise.allSettled([
      shellRequest<ShellMe>("/auth/me", { signal }),
      shellRequest<ShellStop>("/security/stop", { signal }),
      shellRequest<ShellPage<ShellApproval>>("/security/approvals?status=pending&limit=5", { signal }),
      shellRequest<ShellPage<ShellTask>>("/tasks?status=running&limit=3", { signal }),
      shellRequest<ShellPage<ShellTask>>("/tasks?status=waiting_approval&limit=3", { signal }),
      shellRequest<{ models: ShellModels | null }>("/overview/state", { signal }),
    ]);
    if (signal.aborted) return;
    const tasksErr = running.status === "rejected" ? running : waiting.status === "rejected" ? waiting : null;
    setState({
      me: settle(me),
      stop: settle(stop),
      approvals: settle(
        approvals.status === "fulfilled" ? { status: "fulfilled", value: approvals.value.items } : approvals,
      ),
      tasks: tasksErr
        ? settle(tasksErr)
        : settle({
            status: "fulfilled",
            value: [
              ...(waiting.status === "fulfilled" ? waiting.value.items : []),
              ...(running.status === "fulfilled" ? running.value.items : []),
            ],
          }),
      models: settle(overview.status === "fulfilled" ? { status: "fulfilled", value: overview.value.models } : overview),
    });
  }, []);

  useEffect(() => {
    void load();
    const tick = () => {
      if (document.visibilityState === "visible") void load();
    };
    const id = setInterval(tick, POLL_MS);
    document.addEventListener("visibilitychange", tick);
    return () => {
      clearInterval(id);
      document.removeEventListener("visibilitychange", tick);
      abort.current?.abort();
    };
  }, [load]);

  return { ...state, refresh: () => void load() };
}
