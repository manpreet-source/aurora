"use client";
import { useCallback, useEffect, useState } from "react";
import { toErrorInfo, type ErrorInfo } from "./api";

/** Load on mount with abort, honest error info and manual reload. */
export function useLoad<T>(fn: (signal: AbortSignal) => Promise<T>) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<ErrorInfo | null>(null);
  const [loading, setLoading] = useState(true);
  const [tick, setTick] = useState(0);
  // eslint-disable-next-line react-hooks/exhaustive-deps
  const run = useCallback(fn, []);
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

/** One-shot action (POST) with pending/error/result state. */
export function useAction<A extends unknown[], T>(fn: (...a: A) => Promise<T>) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<ErrorInfo | null>(null);
  const [pending, setPending] = useState(false);
  const run = useCallback(async (...a: A) => {
    setPending(true);
    setError(null);
    try { const d = await fn(...a); setData(d); return d; }
    catch (e) { setError(toErrorInfo(e)); return null; }
    finally { setPending(false); }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);
  return { data, error, pending, run };
}
