"use client";
/** Endpoints added in the model-centre upgrade (CONTRACT hf_integration, embeddings, compute, telemetry, training). Uses the shared client. */
import { apiClient } from "@/lib/api/client";

export type Availability = "available" | "simulation" | "unverified" | "not_configured" | "unavailable";

export interface HFStatus { token_configured: boolean; availability: Availability; hub_url: string; live_verified: boolean; detail: string }
export interface HFModel {
  repo_id: string; pipeline_tag: string | null; license: string | null; size_bytes: number | null; downloads: number | null;
  likes: number | null; gated: boolean; tags: string[]; last_modified: string | null; licence_warnings: string[]; source_url: string;
}
export interface DownloadPlan {
  id: string; repo_id: string; revision: string; status: string; estimated_size_bytes: number | null; files: string[];
  licence_warnings: string[]; approval_id: string | null; created_at: string;
}
export interface EmbeddingProvider { name: string; kind: string; model: string; dim: number | null; version: string; availability: Availability; neural: boolean; detail: string }
export interface RerankOut { reranker: string; neural: boolean; items: { index: number; score: number; text: string }[] }
export interface VectorStats { rows: { owner_module: string; provider: string; model: string; dim: number; version: string; count: number }[]; total: number; stale: number }
export interface Hardware {
  cpu_model: string; cpu_logical: number; cpu_physical: number | null; ram_total_mb: number; disk_total_gb: number; disk_free_gb: number;
  os: string; arch: string; gpus: { vendor: string; name: string; memory_mb: number | null; backend: string }[]; accelerator: string; detected_at: string;
}
export interface ComputeStatus {
  cpu_percent: number; ram_percent: number; ram_available_mb: number; load_avg_1m: number | null; active_leases: number; queued: number;
  cloud_enabled: boolean; sampled_at: string;
}
export interface Placement { target: string; reason: string; requires_approval: boolean; cloud_available: boolean }
export interface GpuMetrics {
  availability: Availability; detail: string;
  devices: { index: number; name: string; memory_total_mb: number | null; memory_used_mb: number | null; utilization_percent: number | null; source: string }[];
}
export interface Trainer { name: string; description: string; availability: Availability; requires_gpu: boolean; detail: string }
export interface TrainingJob { id: string; state?: string; status?: string; name?: string; trainer?: string; created_at?: string }
export interface PageOf<T> { items: T[]; next_cursor?: string | null }

const c = apiClient;
export const extApi = {
  hfStatus: (s?: AbortSignal) => c.get<HFStatus>("/hf/status", undefined, s),
  hfSearch: (q: { q: string; pipeline_tag?: string; limit?: number }, s?: AbortSignal) => c.get<HFModel[]>("/hf/models/search", q, s),
  hfDetail: (repo_id: string, s?: AbortSignal) => c.get<HFModel>("/hf/models/detail", { repo_id }, s),
  hfPlans: (s?: AbortSignal) => c.get<PageOf<DownloadPlan>>("/hf/download-plans", { limit: 20 }, s),
  hfCreatePlan: (b: { repo_id: string; revision: string; purpose: string }) => c.post<DownloadPlan>("/hf/download-plans", b),
  embProviders: (s?: AbortSignal) => c.get<EmbeddingProvider[]>("/embeddings/providers", undefined, s),
  embStats: (s?: AbortSignal) => c.get<VectorStats>("/embeddings/stats", undefined, s),
  rerank: (b: { query: string; candidates: string[]; top_k?: number }) => c.post<RerankOut>("/embeddings/rerank", b),
  hardware: (s?: AbortSignal) => c.get<Hardware>("/compute/hardware", undefined, s),
  computeStatus: (s?: AbortSignal) => c.get<ComputeStatus>("/compute/status", undefined, s),
  decide: (b: { kind: string; needs_gpu: boolean; data_sensitivity: string }) => c.post<Placement>("/compute/decide", b),
  gpu: (s?: AbortSignal) => c.get<GpuMetrics>("/telemetry/gpu", undefined, s),
  trainers: (s?: AbortSignal) => c.get<Trainer[]>("/training/trainers", undefined, s),
  jobs: (s?: AbortSignal) => c.get<PageOf<TrainingJob>>("/training/jobs", { limit: 5 }, s),
};

export const availTone = (a: Availability): "ok" | "warm" | "danger" | "neutral" =>
  a === "available" ? "ok" : a === "simulation" || a === "unverified" ? "warm" : a === "unavailable" ? "danger" : "neutral";

export function fmtBytes(n: number | null): string {
  if (n == null) return "unknown";
  const u = ["B", "KB", "MB", "GB", "TB"];
  let i = 0, v = n;
  while (v >= 1024 && i < u.length - 1) { v /= 1024; i++; }
  return `${v.toFixed(v >= 10 || i === 0 ? 0 : 1)} ${u[i]}`;
}
