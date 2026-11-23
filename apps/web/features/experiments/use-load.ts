"use client";
import { useCallback, useEffect, useRef, useState } from "react";
import { toErrorInfo, type ErrorInfo } from "./api";

/** Load on mount / dep change with abort, honest error info, manual reload and optional silent polling. */
export function useLoad<T>(fn: (signal: AbortSignal) => Promise<T>, deps: unknown[], pollMs?: number | null) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<ErrorInfo | null>(null);
  const [loading, setLoading] = useState(true);
  const [tick, setTick] = useState(0);
  const fnRef = useRef(fn);
  fnRef.current = fn;
  // eslint-disable-next-line react-hooks/exhaustive-deps
  const key = JSON.stringify(deps);
  useEffect(() => {
    const c = new AbortController();
    setLoading(true);
    setError(null);
    fnRef.current(c.signal).then(
      (d) => { if (!c.signal.aborted) { setData(d); setLoading(false); } },
      (e) => { if (!c.signal.aborted) { setError(toErrorInfo(e)); setLoading(false); } },
    );
    return () => c.abort();
  }, [key, tick]);
  useEffect(() => {
    if (!pollMs) return;
    const c = new AbortController();
    const id = setInterval(() => {
      fnRef.current(c.signal).then((d) => { if (!c.signal.aborted) setData(d); }, () => undefined);
    }, pollMs);
    return () => { clearInterval(id); c.abort(); };
  }, [pollMs, key, tick]);
  const reload = useCallback(() => setTick((t) => t + 1), []);
  return { data, error, loading, reload };
}
