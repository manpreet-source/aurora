"use client";
import { useCallback, useEffect, useRef, useState } from "react";
import type { Page } from "@/lib/api/types";
import { toErrorInfo, type ErrorInfo } from "./api";

/** Cursor-paginated list that accumulates pages; resets when `deps` change. */
export function usePages<T>(fetchPage: (cursor: string | null, signal: AbortSignal) => Promise<Page<T>>, deps: unknown[]) {
  const [items, setItems] = useState<T[]>([]);
  const [next, setNext] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<ErrorInfo | null>(null);
  const [tick, setTick] = useState(0);
  const fnRef = useRef(fetchPage);
  fnRef.current = fetchPage;
  const ctl = useRef<AbortController | null>(null);
  const key = JSON.stringify(deps);

  const load = useCallback((cursor: string | null) => {
    ctl.current?.abort();
    const c = new AbortController();
    ctl.current = c;
    setLoading(true);
    setError(null);
    fnRef.current(cursor, c.signal).then(
      (p) => { if (!c.signal.aborted) { setItems((prev) => (cursor ? [...prev, ...p.items] : p.items)); setNext(p.next_cursor); setLoading(false); } },
      (e) => { if (!c.signal.aborted) { setError(toErrorInfo(e)); setLoading(false); } },
    );
  }, []);

  useEffect(() => { load(null); return () => ctl.current?.abort(); }, [key, tick, load]);
  return { items, loading, error, hasMore: next !== null, more: () => load(next), reload: () => setTick((t) => t + 1) };
}
