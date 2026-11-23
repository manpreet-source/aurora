"use client";
/** Robotics adapter over the shared API client. Types mirror backend/aurora/contracts/robotics.py. Paths are relative to /api/v1. */
import { useCallback, useEffect, useRef, useState } from "react";
import { apiClient } from "@/lib/api/client";
import { describeError, isAbortError, isApiError } from "@/lib/api/errors";
import type { MeOut, Page } from "@/lib/api/types";

export type Availability = "available" | "simulation" | "unverified" | "not_configured" | "unavailable";
export type AdapterKind = "simulated" | "real";
export type CommandStatus = "pending_approval" | "rejected" | "executed" | "failed" | "unavailable";
export type Params = Record<string, unknown>;

export interface AdapterOut { name: string; kind: AdapterKind; availability: Availability; description: string; supported_actions: string[]; detail: string }
export interface ProfileCreate { name: string; adapter: string; limits: Params; description: string }
export interface ProfileOut extends ProfileCreate { id: string; created_at: string }
export interface DeviceCreate { name: string; adapter: string; profile_id: string | null; connection: Params }
export interface DeviceOut {
  id: string; name: string; adapter: string; profile_id: string | null; kind: AdapterKind;
  availability: Availability; simulated: boolean; state: Params; created_at: string;
}
export interface CommandIn { action: string; params: Params; approval_id?: string | null }
export interface CommandOut {
  id: string; device_id: string; action: string; params: Params; risk_level: string; status: CommandStatus;
  approval_id: string | null; simulated: boolean; result: Params | null; error: string | null; issued_by: string; created_at: string;
}

export const roboticsApi = {
  me: (s?: AbortSignal) => apiClient.get<MeOut>("/auth/me", undefined, s),
  adapters: (s?: AbortSignal) => apiClient.get<AdapterOut[]>("/robotics/adapters", undefined, s),
  profiles: (s?: AbortSignal) => apiClient.get<ProfileOut[]>("/robotics/profiles", undefined, s),
  createProfile: (b: ProfileCreate) => apiClient.post<ProfileOut>("/robotics/profiles", b),
  devices: (s?: AbortSignal) => apiClient.get<DeviceOut[]>("/robotics/devices", undefined, s),
  createDevice: (b: DeviceCreate) => apiClient.post<DeviceOut>("/robotics/devices", b),
  deleteDevice: (id: string) => apiClient.delete(`/robotics/devices/${encodeURIComponent(id)}`),
  state: (id: string, s?: AbortSignal) => apiClient.get<Params>(`/robotics/devices/${encodeURIComponent(id)}/state`, undefined, s),
  command: (id: string, b: CommandIn) => apiClient.post<CommandOut>(`/robotics/devices/${encodeURIComponent(id)}/commands`, b),
  commands: (id: string, q: { status?: string; cursor?: string | null }, s?: AbortSignal) =>
    apiClient.get<Page<CommandOut>>(`/robotics/devices/${encodeURIComponent(id)}/commands`, { limit: 25, ...q }, s),
};

export interface ErrInfo { message: string; status?: number; code?: string; requestId?: string | null }
export function toErr(e: unknown): ErrInfo {
  return isApiError(e)
    ? { message: describeError(e), status: e.status, code: e.code, requestId: e.requestId }
    : { message: describeError(e) };
}
export const can = (perms: readonly string[] | undefined, p: string): boolean => !!perms && (perms.includes("*") || perms.includes(p));

export interface Loaded<T> { data: T | null; error: ErrInfo | null; loading: boolean; reload: () => void }
export function useLoad<T>(fn: ((s: AbortSignal) => Promise<T>) | null, key: string): Loaded<T> {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<ErrInfo | null>(null);
  const [loading, setLoading] = useState(fn !== null);
  const [tick, setTick] = useState(0);
  const fnRef = useRef(fn);
  fnRef.current = fn;
  useEffect(() => {
    const f = fnRef.current;
    setData(null);
    if (!f) { setLoading(false); setError(null); return; }
    const ac = new AbortController();
    setLoading(true);
    f(ac.signal)
      .then((d) => { setData(d); setError(null); })
      .catch((e) => { if (!isAbortError(e)) setError(toErr(e)); })
      .finally(() => { if (!ac.signal.aborted) setLoading(false); });
    return () => ac.abort();
  }, [key, tick]);
  const reload = useCallback(() => setTick((t) => t + 1), []);
  return { data, error, loading, reload };
}

export interface Paged<T> { items: T[]; error: ErrInfo | null; loading: boolean; loadingMore: boolean; hasMore: boolean; more: () => void; reload: () => void }
export function usePaged<T>(fetchPage: ((cursor: string | null, s: AbortSignal) => Promise<Page<T>>) | null, key: string): Paged<T> {
  const [items, setItems] = useState<T[]>([]);
  const [cursor, setCursor] = useState<string | null>(null);
  const [error, setError] = useState<ErrInfo | null>(null);
  const [loading, setLoading] = useState(fetchPage !== null);
  const [loadingMore, setLoadingMore] = useState(false);
  const [tick, setTick] = useState(0);
  const fnRef = useRef(fetchPage);
  fnRef.current = fetchPage;
  const acRef = useRef<AbortController | null>(null);
  useEffect(() => {
    const f = fnRef.current;
    setItems([]); setCursor(null);
    if (!f) { setLoading(false); setError(null); return; }
    const ac = new AbortController();
    acRef.current = ac;
    setLoading(true);
    f(null, ac.signal)
      .then((p) => { setItems(p.items); setCursor(p.next_cursor); setError(null); })
      .catch((e) => { if (!isAbortError(e)) setError(toErr(e)); })
      .finally(() => { if (!ac.signal.aborted) setLoading(false); });
    return () => ac.abort();
  }, [key, tick]);
  const more = useCallback(() => {
    const f = fnRef.current;
    if (!cursor || !f || !acRef.current) return;
    const s = acRef.current.signal;
    setLoadingMore(true);
    f(cursor, s)
      .then((p) => { setItems((prev) => { const seen = new Set((prev as { id?: string }[]).map((x) => x.id)); return [...prev, ...p.items.filter((x) => !seen.has((x as { id?: string }).id))]; }); setCursor(p.next_cursor); })
      .catch((e) => { if (!isAbortError(e)) setError(toErr(e)); })
      .finally(() => setLoadingMore(false));
  }, [cursor]);
  const reload = useCallback(() => setTick((t) => t + 1), []);
  return { items, error, loading, loadingMore, hasMore: cursor !== null, more, reload };
}

/** Parse a JSON object field. Empty string = {}. */
export function parseJsonObject(text: string): { value: Params } | { error: string } {
  const t = text.trim();
  if (!t) return { value: {} };
  try {
    const v: unknown = JSON.parse(t);
    if (v === null || typeof v !== "object" || Array.isArray(v)) return { error: "Must be a JSON object, e.g. {\"joint\": 1, \"angle\": 0.5}." };
    return { value: v as Params };
  } catch {
    return { error: "Not valid JSON." };
  }
}
