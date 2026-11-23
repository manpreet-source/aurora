"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { apiClient } from "@/lib/api/client";
import type { OverviewState } from "@/lib/api/types";

export interface OverviewError {
  message: string;
  requestId: string | null;
}

export interface UseOverview {
  data: OverviewState | null;
  error: OverviewError | null;
  loading: boolean;
  refreshing: boolean;
  refresh: () => void;
}

function toOverviewError(e: unknown): OverviewError {
  if (e instanceof Error) {
    const rid = (e as { requestId?: string | null }).requestId ?? null;
    return { message: e.message, requestId: rid };
  }
  return { message: "Unknown error while loading overview state.", requestId: null };
}

/** Loads GET /overview/state; polls while auto-refresh is on and the tab is visible. Keeps last good data on failure. */
export function useOverview(autoRefresh: boolean, intervalMs = 15_000): UseOverview {
  const [data, setData] = useState<OverviewState | null>(null);
  const [error, setError] = useState<OverviewError | null>(null);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const inflight = useRef<AbortController | null>(null);

  const load = useCallback(async (initial: boolean) => {
    inflight.current?.abort();
    const ac = new AbortController();
    inflight.current = ac;
    if (!initial) setRefreshing(true);
    try {
      const next = await apiClient.get<OverviewState>("/overview/state", undefined, ac.signal);
      if (ac.signal.aborted) return;
      setData(next);
      setError(null);
    } catch (e) {
      if (ac.signal.aborted) return;
      setError(toOverviewError(e));
    } finally {
      if (!ac.signal.aborted) {
        setLoading(false);
        setRefreshing(false);
      }
    }
  }, []);

  useEffect(() => {
    void load(true);
    return () => inflight.current?.abort();
  }, [load]);

  useEffect(() => {
    if (!autoRefresh) return;
    const id = setInterval(() => {
      if (document.visibilityState === "visible") void load(false);
    }, intervalMs);
    return () => clearInterval(id);
  }, [autoRefresh, intervalMs, load]);

  return { data, error, loading, refreshing, refresh: () => void load(false) };
}
