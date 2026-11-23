"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { createPoller, type Poller } from "../poller";

export interface PollingOptions<T> {
  /** Re-run (and reset data) when any of these change. Compared by JSON value. */
  deps?: readonly unknown[];
  /** null/undefined = fetch once (plain query). */
  intervalMs?: number | null;
  enabled?: boolean;
  stopWhen?: (data: T) => boolean;
  /** Skip ticks while the tab is hidden (default true). */
  pauseWhenHidden?: boolean;
}

export interface PollingResult<T> {
  data: T | undefined;
  /** Last error; `data` keeps the previous value so the UI can show it as stale. */
  error: unknown;
  /** True while a request is in flight (including the first). */
  loading: boolean;
  /** Epoch ms of the last successful fetch. */
  updatedAt: number | null;
  refetch: () => Promise<void>;
}

/** Fetch once or on an interval, with abort on unmount/deps change. Errors are surfaced, never swallowed. */
export function usePolling<T>(fetcher: (signal: AbortSignal) => Promise<T>, opts: PollingOptions<T> = {}): PollingResult<T> {
  const { intervalMs = null, enabled = true, pauseWhenHidden = true } = opts;
  const fetcherRef = useRef(fetcher);
  fetcherRef.current = fetcher;
  const stopRef = useRef(opts.stopWhen);
  stopRef.current = opts.stopWhen;
  const pollerRef = useRef<Poller | null>(null);

  const [state, setState] = useState<{ data: T | undefined; error: unknown; updatedAt: number | null }>({
    data: undefined,
    error: null,
    updatedAt: null,
  });
  const [loading, setLoading] = useState(enabled);
  const key = JSON.stringify(opts.deps ?? []);

  useEffect(() => {
    setState({ data: undefined, error: null, updatedAt: null });
    if (!enabled) {
      setLoading(false);
      return;
    }
    const poller = createPoller<T>({
      fetcher: (s) => fetcherRef.current(s),
      intervalMs,
      stopWhen: (d) => stopRef.current?.(d) ?? false,
      isHidden: pauseWhenHidden ? () => typeof document !== "undefined" && document.hidden : undefined,
      onData: (data) => setState({ data, error: null, updatedAt: Date.now() }),
      onError: (error) => setState((p) => ({ ...p, error })),
      onLoading: setLoading,
    });
    pollerRef.current = poller;
    poller.start();
    const onVisible = (): void => {
      if (!document.hidden && intervalMs) void poller.refresh();
    };
    if (pauseWhenHidden && intervalMs) document.addEventListener("visibilitychange", onVisible);
    return () => {
      document.removeEventListener("visibilitychange", onVisible);
      poller.stop();
      pollerRef.current = null;
    };
  }, [key, enabled, intervalMs, pauseWhenHidden]);

  const refetch = useCallback(async () => {
    await pollerRef.current?.refresh();
  }, []);

  return { ...state, loading, refetch };
}

/** One-shot query (no polling). */
export function useApiQuery<T>(
  fetcher: (signal: AbortSignal) => Promise<T>,
  deps: readonly unknown[] = [],
  opts: Omit<PollingOptions<T>, "deps" | "intervalMs"> = {},
): PollingResult<T> {
  return usePolling(fetcher, { ...opts, deps, intervalMs: null });
}
