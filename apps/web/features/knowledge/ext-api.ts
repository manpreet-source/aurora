/** Network access for the documents / graph / consolidation / embeddings tabs. Routes: CONTRACT sections 6-8. */
import { shellRequest } from "@/components/shell/shell-api";
import type { MemoryRecordOut, MemorySearchHit, Ok, Page, SearchMode } from "@/lib/api/types";
import type {
  ChunkOut, ContradictionOut, DocHitOut, DocIngestIn, DocumentOut, DuplicateGroupOut, EmbeddingProviderOut,
  EntityOut, GraphBackendOut, GraphExportOut, GraphStatsOut, NeighbourhoodOut, PoisonReviewItemOut, RunOut, VectorStatsOut,
} from "./ext-types";
import { qs } from "./util";

type Sig = AbortSignal | undefined;
const post = <T>(path: string, body?: unknown, signal?: Sig) => shellRequest<T>(path, { method: "POST", body, signal });

export const docsApi = {
  list: (q: { status?: string; collection?: string; q?: string }, cursor: string | null, signal?: Sig) =>
    shellRequest<Page<DocumentOut>>(`/documents${qs({ ...q, limit: 25, cursor })}`, { signal }),
  ingest: (body: DocIngestIn) => post<DocumentOut>("/documents", body),
  get: (id: string, signal?: Sig) => shellRequest<DocumentOut>(`/documents/${id}`, { signal }),
  chunks: (id: string, signal?: Sig) => shellRequest<Page<ChunkOut>>(`/documents/${id}/chunks?limit=50`, { signal }),
  reingest: (id: string) => post<DocumentOut>(`/documents/${id}/reingest`),
  remove: (id: string) => shellRequest<void>(`/documents/${id}`, { method: "DELETE" }),
  search: (query: string, k: number, rerank: boolean, signal?: Sig) =>
    post<DocHitOut[]>("/documents/search", { query, k, rerank }, signal),
};

export const graphApi = {
  exportGraph: (limit: number, type: string, signal?: Sig) =>
    shellRequest<GraphExportOut>(`/knowledge-graph/export${qs({ limit, type })}`, { signal }),
  stats: (signal?: Sig) => shellRequest<GraphStatsOut>("/knowledge-graph/stats", { signal }),
  backends: (signal?: Sig) => shellRequest<GraphBackendOut[]>("/knowledge-graph/backends", { signal }),
  neighbourhood: (id: string, signal?: Sig) =>
    shellRequest<NeighbourhoodOut>(`/knowledge-graph/entities/${id}/neighbourhood?depth=1&limit=50`, { signal }),
  entity: (id: string, signal?: Sig) => shellRequest<EntityOut>(`/knowledge-graph/entities/${id}`, { signal }),
};

export const reviewApi = {
  runs: (signal?: Sig) => shellRequest<Page<RunOut>>("/consolidation/runs?limit=5", { signal }),
  startRun: (kind: string, dryRun: boolean) => post<RunOut>("/consolidation/runs", { kind, dry_run: dryRun }),
  duplicates: (status: string, signal?: Sig) => shellRequest<Page<DuplicateGroupOut>>(`/consolidation/duplicates${qs({ status, limit: 50 })}`, { signal }),
  decideDuplicate: (id: string, action: "merge" | "dismiss", keep: string | null) =>
    post<DuplicateGroupOut>(`/consolidation/duplicates/${id}/decision`, { action, keep_record_id: keep }),
  contradictions: (status: string, signal?: Sig) => shellRequest<Page<ContradictionOut>>(`/consolidation/contradictions${qs({ status, limit: 50 })}`, { signal }),
  resolveContradiction: (id: string, status: "resolved" | "dismissed", resolution: string, keep: string | null) =>
    post<ContradictionOut>(`/consolidation/contradictions/${id}/resolve`, { status, resolution, keep_record_id: keep }),
  poison: (status: string, signal?: Sig) => shellRequest<Page<PoisonReviewItemOut>>(`/consolidation/poison-review${qs({ status, limit: 50 })}`, { signal }),
  decidePoison: (id: string, action: "release" | "purge", note: string | null) =>
    post<PoisonReviewItemOut>(`/consolidation/poison-review/${id}/decision`, { action, note }),
  record: (id: string, signal?: Sig) => shellRequest<MemoryRecordOut>(`/memory/records/${id}`, { signal }),
};

export const retrievalApi = {
  providers: (signal?: Sig) => shellRequest<EmbeddingProviderOut[]>("/embeddings/providers", { signal }),
  vectorStats: (signal?: Sig) => shellRequest<VectorStatsOut>("/embeddings/stats", { signal }),
  memory: (query: string, mode: SearchMode, k: number, signal?: Sig) =>
    shellRequest<MemorySearchHit[]>("/memory/search", { method: "POST", body: { query, mode, k }, signal }),
};

export type { Ok };
