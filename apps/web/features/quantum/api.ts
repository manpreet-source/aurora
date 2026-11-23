"use client";
/** Adapter between the quantum page and the shared API client. Paths are relative to /api/v1. */
import { apiClient, newIdempotencyKey } from "@/lib/api/client";
import { describeError, isApiError } from "@/lib/api/errors";
import type { Page } from "@/lib/api/types";
import type * as T from "./types";

const c = apiClient;
const enc = encodeURIComponent;
type S = AbortSignal | undefined;

export const quantumApi = {
  capabilities: (s?: S) => c.get<T.QuantumCapabilitiesOut>("/quantum/capabilities", undefined, s),
  circuits: (q: { cursor?: string | null }, s?: S) => c.get<Page<T.CircuitOut>>("/quantum/circuits", { limit: 50, ...q }, s),
  saveCircuit: (b: T.CircuitCreate) => c.post<T.CircuitOut>("/quantum/circuits", b, { idempotencyKey: newIdempotencyKey() }),
  deleteCircuit: (id: string) => c.delete(`/quantum/circuits/${enc(id)}`),
  submit: (b: T.QuantumJobCreate) => c.post<T.QuantumJobOut>("/quantum/jobs", b, { idempotencyKey: newIdempotencyKey() }),
  jobs: (q: { state?: string; cursor?: string | null }, s?: S) => c.get<Page<T.QuantumJobOut>>("/quantum/jobs", { limit: 25, ...q }, s),
  job: (id: string, s?: S) => c.get<T.QuantumJobOut>(`/quantum/jobs/${enc(id)}`, undefined, s),
  cancel: (id: string) => c.post<T.QuantumJobOut>(`/quantum/jobs/${enc(id)}/cancel`),
  providers: (s?: S) => c.get<T.ProviderOut[]>("/quantum/providers", undefined, s),
  providerCaps: (name: string, s?: S) => c.get<T.ProviderCapabilityOut>(`/quantum/providers/${enc(name)}/capabilities`, undefined, s),
  crosscheck: (b: { circuit: T.Circuit; shots: number; seed: number; tolerance: number }) => c.post<T.CrossCheckOut>("/quantum/providers/crosscheck", b),
  vqe: (b: T.VqeIn) => c.post<T.VqeOut>("/quantum/vqe/demo", b),
};

export interface ErrInfo { message: string; status?: number; requestId?: string | null }
export function toErr(e: unknown): ErrInfo {
  return { message: describeError(e), status: isApiError(e) ? e.status : undefined, requestId: isApiError(e) ? e.requestId : null };
}
