/**
 * All network access for the knowledge page lives here so the transport can be swapped for
 * `lib/api/client` in one place. Routes: CONTRACT section 6 (memory).
 */
import { shellRequest, ShellApiError } from "@/components/shell/shell-api";
import type {
  MemoryCreate,
  MemoryListQuery,
  MemoryRecordOut,
  MemorySearchHit,
  MemorySearchIn,
  MemoryStats,
  MemoryUpdate,
  Ok,
  Page,
  VerifyIn,
} from "@/lib/api/types";

import { qs } from "./util";

export const PAGE_SIZE = 25;

export interface ErrorInfo {
  message: string;
  requestId: string | null;
  status: number | null;
  code: string | null;
}

export function toErrorInfo(e: unknown): ErrorInfo {
  if (e instanceof ShellApiError) return { message: e.message, requestId: e.requestId, status: e.status, code: e.code };
  return { message: e instanceof Error ? e.message : "Unexpected error", requestId: null, status: null, code: null };
}

export const memoryApi = {
  me: (signal?: AbortSignal) => shellRequest<{ permissions: string[] }>("/auth/me", { signal }),
  list: (q: MemoryListQuery, cursor: string | null, signal?: AbortSignal) =>
    shellRequest<Page<MemoryRecordOut>>(`/memory/records${qs({ ...q, limit: PAGE_SIZE, cursor })}`, { signal }),
  stats: (signal?: AbortSignal) => shellRequest<MemoryStats>("/memory/stats", { signal }),
  search: (body: MemorySearchIn, signal?: AbortSignal) =>
    shellRequest<MemorySearchHit[]>("/memory/search", { method: "POST", body, signal }),
  create: (body: MemoryCreate) => shellRequest<MemoryRecordOut>("/memory/records", { method: "POST", body }),
  update: (id: string, body: MemoryUpdate) => shellRequest<MemoryRecordOut>(`/memory/records/${id}`, { method: "PATCH", body }),
  remove: (id: string) => shellRequest<void>(`/memory/records/${id}`, { method: "DELETE" }),
  verify: (id: string, body: VerifyIn) => shellRequest<MemoryRecordOut>(`/memory/records/${id}/verify`, { method: "POST", body }),
  release: (id: string) => shellRequest<MemoryRecordOut>(`/memory/records/${id}/release`, { method: "POST" }),
  purgeExpired: () => shellRequest<Ok>("/memory/purge-expired", { method: "POST" }),
};
