"use client";
import { useCallback, useEffect, useState } from "react";
import { toErrorInfo, type ErrorInfo } from "./api";

/** Load-on-mount/dep-change with abort, honest error info and manual reload. */
export function useLoad<T>(fn: (signal: AbortSignal) => Promise<T>, deps: unknown[]) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<ErrorInfo | null>(null);
  const [loading, setLoading] = useState(true);
  const [tick, setTick] = useState(0);
  // eslint-disable-next-line react-hooks/exhaustive-deps
  const run = useCallback(fn, deps);
  useEffect(() => {
    const c = new AbortController();
    setLoading(true);
    setError(null);
    run(c.signal).then(
      (d) => { if (!c.signal.aborted) { setData(d); setLoading(false); } },
      (e) => { if (!c.signal.aborted) { setError(toErrorInfo(e)); setLoading(false); } },
    );
    return () => c.abort();
  }, [run, tick]);
  const reload = useCallback(() => setTick((t) => t + 1), []);
  return { data, error, loading, reload };
}
