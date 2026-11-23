"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { isAbortError } from "../errors";
import { mergePage } from "../query";
import type { Page } from "../types";

export interface CursorListResult<T> {
  items: T[];
  loading: boolean;
  loadingMore: boolean;
  error: unknown;
  hasMore: boolean;
  loadMore: () => Promise<void>;
  /** Reload from the first page. */
  reload: () => Promise<void>;
}

/** Cursor-paginated list. Resets when `deps` change; de-duplicates overlapping pages by `getKey`. */
export function useCursorList<T>(
  fetchPage: (cursor: string | null, signal: AbortSignal) => Promise<Page<T>>,
  getKey: (t: T) => string,
  deps: readonly unknown[] = [],
  opts: { enabled?: boolean } = {},
): CursorListResult<T> {
  const enabled = opts.enabled ?? true;
  const fetchRef = useRef(fetchPage);
  fetchRef.current = fetchPage;
  const keyRef = useRef(getKey);
  keyRef.current = getKey;
  const ctrl = useRef<AbortController | null>(null);
  const cursor = useRef<string | null>(null);
  const gen = useRef(0);
  const [items, setItems] = useState<T[]>([]);
  const [hasMore, setHasMore] = useState(false);
  const [loading, setLoading] = useState(enabled);
  const [loadingMore, setLoadingMore] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const depsKey = JSON.stringify(deps);

  const load = useCallback(async (reset: boolean) => {
    ctrl.current?.abort();
    const c = new AbortController();
    ctrl.current = c;
    const myGen = reset ? ++gen.current : gen.current;
    if (reset) {
      cursor.current = null;
      setLoading(true);
    } else setLoadingMore(true);
    setError(null);
    try {
      const page = await fetchRef.current(cursor.current, c.signal);
      if (c.signal.aborted || myGen !== gen.current) return;
      cursor.current = page.next_cursor;
      setHasMore(page.next_cursor !== null);
      setItems((prev) => (reset ? page.items : mergePage(prev, page.items, keyRef.current)));
    } catch (e) {
      if (c.signal.aborted || isAbortError(e)) return;
      setError(e);
    } finally {
      if (ctrl.current === c) {
        setLoading(false);
        setLoadingMore(false);
      }
    }
  }, []);

  useEffect(() => {
    setItems([]);
    setHasMore(false);
    if (!enabled) {
      setLoading(false);
      return;
    }
    void load(true);
    return () => ctrl.current?.abort();
  }, [depsKey, enabled, load]);

  const loadMore = useCallback(async () => {
    if (cursor.current) await load(false);
  }, [load]);
  const reload = useCallback(() => load(true), [load]);
  return { items, loading, loadingMore, error, hasMore, loadMore, reload };
}
