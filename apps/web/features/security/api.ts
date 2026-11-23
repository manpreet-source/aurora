"use client";
/** Adapter between the security page and the shared API client. Paths are relative to /api/v1. */
import { useCallback, useEffect, useRef, useState } from "react";
import { apiClient, newIdempotencyKey } from "@/lib/api/client";
import { describeError, isAbortError, isApiError } from "@/lib/api/errors";
import { mergePage } from "@/lib/api/query";
import type {
  ApprovalDecisionIn, ApprovalOut, AuditEventOut, AuditQuery, AuditVerifyOut, DecisionOut, EvaluateIn,
  FindingRecordOut, MeOut, Page, PolicyCreate, PolicyOut, PolicyUpdate, ScanIn, ScanOut, SecurityOverview,
  StopIn, StopStateOut, UUID,
} from "@/lib/api/types";

export const securityApi = {
  me: (s?: AbortSignal) => apiClient.get<MeOut>("/auth/me", undefined, s),
  overview: (s?: AbortSignal) => apiClient.get<SecurityOverview>("/security/overview", undefined, s),
  policies: (s?: AbortSignal) => apiClient.get<PolicyOut[]>("/security/policies", undefined, s),
  createPolicy: (b: PolicyCreate) => apiClient.post<PolicyOut>("/security/policies", b),
  updatePolicy: (id: UUID, b: PolicyUpdate) => apiClient.patch<PolicyOut>(`/security/policies/${id}`, b),
  evaluate: (b: EvaluateIn) => apiClient.post<DecisionOut>("/security/evaluate", b),
  approvals: (q: { status?: string; cursor?: string | null }, s?: AbortSignal) =>
    apiClient.get<Page<ApprovalOut>>("/security/approvals", { limit: 25, ...q }, s),
  decide: (id: UUID, b: ApprovalDecisionIn) => apiClient.post<ApprovalOut>(`/security/approvals/${id}/decide`, b),
  stop: (s?: AbortSignal) => apiClient.get<StopStateOut>("/security/stop", undefined, s),
  engage: (b: StopIn) => apiClient.post<StopStateOut>("/security/stop", b),
  release: () => apiClient.post<StopStateOut>("/security/stop/release"),
  scan: (b: ScanIn) => apiClient.post<ScanOut>("/security/scan", b),
  findings: (q: { verdict?: string; cursor?: string | null }, s?: AbortSignal) =>
    apiClient.get<Page<FindingRecordOut>>("/security/findings", { limit: 25, ...q }, s),
  audit: (q: AuditQuery & { cursor?: string | null }, s?: AbortSignal) =>
    apiClient.get<Page<AuditEventOut>>("/audit/events", { limit: 25, ...q }, s),
  verifyAudit: () => apiClient.get<AuditVerifyOut>("/audit/verify"),
};
export { newIdempotencyKey };

export interface ErrInfo { message: string; status?: number; requestId?: string | null }
export function toErr(e: unknown): ErrInfo {
  return { message: describeError(e), status: isApiError(e) ? e.status : undefined, requestId: isApiError(e) ? e.requestId : null };
}

export interface Loaded<T> { data: T | null; error: ErrInfo | null; loading: boolean; reload: () => void; setData: (d: T) => void }

/** Fetch on mount and whenever `key` changes. Aborts stale requests; errors are surfaced, never swallowed. */
export function useLoad<T>(fn: (s: AbortSignal) => Promise<T>, key: string): Loaded<T> {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<ErrInfo | null>(null);
  const [loading, setLoading] = useState(true);
  const [tick, setTick] = useState(0);
  const fnRef = useRef(fn);
  fnRef.current = fn;
  useEffect(() => {
    const ac = new AbortController();
    setLoading(true);
    fnRef.current(ac.signal)
      .then((d) => { setData(d); setError(null); })
      .catch((e) => { if (!isAbortError(e)) setError(toErr(e)); })
      .finally(() => { if (!ac.signal.aborted) setLoading(false); });
    return () => ac.abort();
  }, [key, tick]);
  const reload = useCallback(() => setTick((t) => t + 1), []);
  return { data, error, loading, reload, setData };
}

export interface Paged<T> {
  items: T[]; error: ErrInfo | null; loading: boolean; hasMore: boolean; loadingMore: boolean;
  more: () => void; reload: () => void; replace: (item: T) => void;
}

/** Cursor-paginated list that resets when `key` changes. */
export function usePaged<T extends { id: string }>(fetchPage: (cursor: string | null, s: AbortSignal) => Promise<Page<T>>, key: string): Paged<T> {
  const [items, setItems] = useState<T[]>([]);
  const [cursor, setCursor] = useState<string | null>(null);
  const [error, setError] = useState<ErrInfo | null>(null);
  const [loading, setLoading] = useState(true);
  const [loadingMore, setLoadingMore] = useState(false);
  const [tick, setTick] = useState(0);
  const fnRef = useRef(fetchPage);
  fnRef.current = fetchPage;
  const acRef = useRef<AbortController | null>(null);

  useEffect(() => {
    const ac = new AbortController();
    acRef.current = ac;
    setLoading(true);
    fnRef.current(null, ac.signal)
      .then((p) => { setItems(p.items); setCursor(p.next_cursor); setError(null); })
      .catch((e) => { if (!isAbortError(e)) setError(toErr(e)); })
      .finally(() => { if (!ac.signal.aborted) setLoading(false); });
    return () => ac.abort();
  }, [key, tick]);

  const more = useCallback(() => {
    if (!cursor || !acRef.current) return;
    const s = acRef.current.signal;
    setLoadingMore(true);
    fnRef.current(cursor, s)
      .then((p) => { setItems((xs) => mergePage(xs, p.items, (t) => t.id)); setCursor(p.next_cursor); setError(null); })
      .catch((e) => { if (!isAbortError(e)) setError(toErr(e)); })
      .finally(() => setLoadingMore(false));
  }, [cursor]);

  const reload = useCallback(() => setTick((t) => t + 1), []);
  const replace = useCallback((item: T) => setItems((xs) => xs.map((x) => (x.id === item.id ? item : x))), []);
  return { items, error, loading, hasMore: cursor !== null, loadingMore, more, reload, replace };
}

export function can(perms: readonly string[] | undefined, p: string): boolean {
  return !!perms && (perms.includes("*") || perms.includes(p));
}
