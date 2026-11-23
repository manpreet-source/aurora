"use client";
/**
 * Single adapter between the models page and the shared API client (lib/api/client, per CONTRACT section 10).
 * If the client's call shape changes, only this file changes.
 */
import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "@/lib/api/endpoints";
import type { ModelCreate, ModelListQuery, ModelUpdate, ProviderCreate, ProviderUpdate, RoutingPolicyUpdate, UUID } from "@/lib/api/types";

export interface ErrInfo { message: string; code?: string; requestId?: string | null; status?: number }

export function errInfo(e: unknown): ErrInfo {
  if (e && typeof e === "object") {
    const o = e as { message?: unknown; code?: unknown; requestId?: unknown; status?: unknown };
    return {
      message: typeof o.message === "string" ? o.message : "Request failed",
      code: typeof o.code === "string" ? o.code : undefined,
      requestId: typeof o.requestId === "string" ? o.requestId : null,
      status: typeof o.status === "number" ? o.status : undefined,
    };
  }
  return { message: "Request failed" };
}

export const modelsApi = {
  permissions: (signal?: AbortSignal) => api.auth.me(signal),
  providers: (signal?: AbortSignal) => api.providers.list(signal),
  createProvider: (b: ProviderCreate) => api.providers.create(b),
  updateProvider: (id: UUID, b: ProviderUpdate) => api.providers.update(id, b),
  deleteProvider: (id: UUID) => api.providers.delete(id),
  testProvider: (id: UUID) => api.providers.test(id),
  models: (q: ModelListQuery = {}, signal?: AbortSignal) => api.models.list(q, signal),
  createModel: (b: ModelCreate) => api.models.create(b),
  updateModel: (id: UUID, b: ModelUpdate) => api.models.update(id, b),
  deleteModel: (id: UUID) => api.models.delete(id),
  discover: () => api.models.discover(),
  policy: (signal?: AbortSignal) => api.routing.policy(signal),
  updatePolicy: (b: RoutingPolicyUpdate) => api.routing.updatePolicy(b),
  circuits: (signal?: AbortSignal) => api.routing.circuits(signal),
};

export interface Resource<T> { data: T | null; error: ErrInfo | null; loading: boolean; reload: () => void }

/** Loads on mount and on `reload()`; aborts stale requests; keeps previous data while reloading. */
export function useResource<T>(fetcher: (signal: AbortSignal) => Promise<T>, enabled = true): Resource<T> {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<ErrInfo | null>(null);
  const [loading, setLoading] = useState(enabled);
  const [tick, setTick] = useState(0);
  const fetchRef = useRef(fetcher);
  fetchRef.current = fetcher;

  useEffect(() => {
    if (!enabled) { setLoading(false); return; }
    const ac = new AbortController();
    setLoading(true);
    fetchRef.current(ac.signal)
      .then((d) => { if (!ac.signal.aborted) { setData(d); setError(null); } })
      .catch((e: unknown) => { if (!ac.signal.aborted) setError(errInfo(e)); })
      .finally(() => { if (!ac.signal.aborted) setLoading(false); });
    return () => ac.abort();
  }, [tick, enabled]);

  const reload = useCallback(() => setTick((t) => t + 1), []);
  return { data, error, loading, reload };
}
