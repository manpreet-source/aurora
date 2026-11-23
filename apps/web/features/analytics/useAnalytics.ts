"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { apiClient } from "@/lib/api/client";
import type { OverviewState, TaskStats, UsagePoint, UsageSummary } from "@/lib/api/types";
import { rangeSince } from "./model";

export interface SectionState<T> {
  data: T | null;
  error: { message: string; requestId: string | null } | null;
  loading: boolean;
}

function toErr(e: unknown): { message: string; requestId: string | null } {
  if (e instanceof Error) return { message: e.message, requestId: (e as { requestId?: string | null }).requestId ?? null };
  return { message: "Unknown error.", requestId: null };
}

function isAbort(e: unknown): boolean {
  return e instanceof DOMException && e.name === "AbortError";
}

const init = <T,>(): SectionState<T> => ({ data: null, error: null, loading: true });

export interface Analytics {
  byModel: SectionState<UsageSummary>;
  byProvider: SectionState<UsageSummary>;
  series: SectionState<UsagePoint[]>;
  tasks: SectionState<TaskStats>;
  overview: SectionState<OverviewState>;
  refreshing: boolean;
  refresh: () => void;
}

/** Each endpoint loads independently so one failure (e.g. missing permission) never blanks the page. Last good data is kept on refresh failure. */
export function useAnalytics(days: number): Analytics {
  const [byModel, setByModel] = useState(init<UsageSummary>());
  const [byProvider, setByProvider] = useState(init<UsageSummary>());
  const [series, setSeries] = useState(init<UsagePoint[]>());
  const [tasks, setTasks] = useState(init<TaskStats>());
  const [overview, setOverview] = useState(init<OverviewState>());
  const [pending, setPending] = useState(0);
  const ac = useRef<AbortController | null>(null);

  const load = useCallback(() => {
    ac.current?.abort();
    const c = new AbortController();
    ac.current = c;
    const since = rangeSince(days);
    const run = <T,>(set: React.Dispatch<React.SetStateAction<SectionState<T>>>, path: string, query?: object) => {
      set((s) => ({ ...s, loading: true }));
      setPending((n) => n + 1);
      apiClient
        .request<T>("GET", path, { query, signal: c.signal })
        .then((data) => set({ data, error: null, loading: false }))
        .catch((e: unknown) => {
          if (isAbort(e)) return;
          set((s) => ({ ...s, error: toErr(e), loading: false }));
        })
        .finally(() => setPending((n) => Math.max(0, n - 1)));
    };
    run(setByModel, "/usage/summary", { since, group_by: "model" });
    run(setByProvider, "/usage/summary", { since, group_by: "provider" });
    run(setSeries, "/usage/timeseries", { days });
    run(setTasks, "/tasks/stats");
    run(setOverview, "/overview/state");
  }, [days]);

  useEffect(() => {
    load();
    return () => ac.current?.abort();
  }, [load]);

  const anyLoaded = [byModel, byProvider, series, tasks, overview].some((s) => s.data);
  return { byModel, byProvider, series, tasks, overview, refreshing: pending > 0 && anyLoaded, refresh: load };
}
