"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { describeError } from "./api";
import type { Page } from "./api";

export interface Query<T> {
  data: T | undefined;
  error: string | null;
  loading: boolean;
  reload: () => void;
}

const aborted = (e: unknown): boolean => typeof e === "object" && e !== null && (e as { name?: string }).name === "AbortError";

/** Fetch once (and on `reload`/dep change). Errors are surfaced as text, never swallowed. */
export function useQuery<T>(fetcher: (s: AbortSignal) => Promise<T>, deps: readonly unknown[] = [], enabled = true): Query<T> {
  const ref = useRef(fetcher);
  ref.current = fetcher;
  const [data, setData] = useState<T | undefined>();
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(enabled);
  const [tick, setTick] = useState(0);
  const key = JSON.stringify(deps);
  useEffect(() => {
    if (!enabled) {
      setLoading(false);
      return;
    }
    const c = new AbortController();
    setLoading(true);
    ref.current(c.signal)
      .then((d) => {
        if (c.signal.aborted) return;
        setData(d);
        setError(null);
      })
      .catch((e: unknown) => {
        if (!aborted(e) && !c.signal.aborted) setError(describeError(e));
      })
      .finally(() => {
        if (!c.signal.aborted) setLoading(false);
      });
    return () => c.abort();
  }, [key, tick, enabled]);
  const reload = useCallback(() => setTick((t) => t + 1), []);
  return { data, error, loading, reload };
}

export interface CursorList<T> {
  items: T[];
  error: string | null;
  loading: boolean;
  loadingMore: boolean;
  hasMore: boolean;
  loadMore: () => void;
  reload: () => void;
}

/** Cursor-paginated list; resets when deps change. */
export function useCursorQuery<T>(
  fetchPage: (cursor: string | null, s: AbortSignal) => Promise<Page<T>>,
  deps: readonly unknown[] = [],
  enabled = true,
): CursorList<T> {
  const ref = useRef(fetchPage);
  ref.current = fetchPage;
  const [items, setItems] = useState<T[]>([]);
  const [next, setNext] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(enabled);
  const [loadingMore, setLoadingMore] = useState(false);
  const [tick, setTick] = useState(0);
  const ctl = useRef<AbortController | null>(null);
  const key = JSON.stringify(deps);

  useEffect(() => {
    if (!enabled) {
      setLoading(false);
      return;
    }
    const c = new AbortController();
    ctl.current = c;
    setLoading(true);
    setError(null);
    ref.current(null, c.signal)
      .then((p) => {
        if (c.signal.aborted) return;
        setItems(p.items);
        setNext(p.next_cursor);
      })
      .catch((e: unknown) => {
        if (!aborted(e) && !c.signal.aborted) {
          setItems([]);
          setNext(null);
          setError(describeError(e));
        }
      })
      .finally(() => {
        if (!c.signal.aborted) setLoading(false);
      });
    return () => c.abort();
  }, [key, tick, enabled]);

  const loadMore = useCallback(() => {
    if (!next || !ctl.current) return;
    const c = ctl.current;
    setLoadingMore(true);
    ref.current(next, c.signal)
      .then((p) => {
        if (c.signal.aborted) return;
        setItems((prev) => [...prev, ...p.items]);
        setNext(p.next_cursor);
      })
      .catch((e: unknown) => {
        if (!aborted(e)) setError(describeError(e));
      })
      .finally(() => setLoadingMore(false));
  }, [next]);

  const reload = useCallback(() => setTick((t) => t + 1), []);
  return { items, error, loading, loadingMore, hasMore: next !== null, loadMore, reload };
}

export interface Action {
  run: <A extends unknown[]>(fn: (...a: A) => Promise<unknown>, ...a: A) => Promise<boolean>;
  busy: boolean;
  error: string | null;
  clear: () => void;
}

/** Runs a write, tracking busy/error. Resolves true on success, false on failure (error text kept). */
export function useAction(): Action {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const run: Action["run"] = useCallback(async (fn, ...a) => {
    setBusy(true);
    setError(null);
    try {
      await fn(...a);
      return true;
    } catch (e) {
      setError(describeError(e));
      return false;
    } finally {
      setBusy(false);
    }
  }, []);
  return { run, busy, error, clear: useCallback(() => setError(null), []) };
}
