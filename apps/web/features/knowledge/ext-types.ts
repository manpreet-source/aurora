/** Wire types for documents, knowledge graph, consolidation and embeddings (mirror backend/aurora/contracts/*). */
import type { Page } from "@/lib/api/types";

export type Availability = "available" | "simulation" | "unverified" | "not_configured" | "unavailable";
export type DocStatus = "queued" | "processing" | "stored" | "duplicate" | "rejected" | "failed";

export interface DocumentOut {
  id: string;
  title: string;
  collection: string;
  status: DocStatus;
  content_type: string;
  doc_class: string;
  sha256: string;
  chunk_count: number;
  char_count: number;
  source: Record<string, unknown>;
  duplicate_of: string | null;
  reject_reason: string | null;
  embedding_model: string | null;
  embedding_neural: boolean | null;
  task_id: string | null;
  created_at: string;
  updated_at: string;
}
export interface DocIngestIn {
  title: string;
  text: string;
  collection: string;
  source: { source_url?: string | null; license?: string | null; reliability?: number | null };
}
export interface ChunkOut {
  id: string;
  document_id: string;
  index: number;
  text: string;
  char_start: number;
  char_end: number;
  page: number | null;
}
export interface Citation {
  document_id: string;
  chunk_id: string;
  title: string;
  chunk_index: number;
  source_url: string | null;
  license: string | null;
  reliability: number | null;
}
export interface DocHitOut {
  chunk: ChunkOut;
  score: number;
  citation: Citation;
  untrusted: boolean;
  embedding_model: string;
}

export interface GraphNode {
  id: string;
  label: string;
  type: string;
  status: string;
  degree: number;
}
export interface GraphLink {
  id: string;
  source: string;
  target: string;
  type: string;
  weight: number;
}
export interface GraphExportOut {
  nodes: GraphNode[];
  links: GraphLink[];
  truncated: boolean;
  counts: Record<string, number>;
}
export interface EvidenceRef {
  source_type: string;
  source_id: string;
  quote: string | null;
}
export interface EntityOut {
  id: string;
  name: string;
  type: string;
  description: string;
  aliases: string[];
  status: string;
  evidence: EvidenceRef[];
  extraction_method: string;
  confidence: number | null;
}
export interface RelationshipOut {
  id: string;
  source_id: string;
  target_id: string;
  type: string;
  evidence: EvidenceRef[];
  weight: number;
  status: string;
  extraction_method: string;
}
export interface NeighbourhoodOut {
  center: EntityOut;
  depth: number;
  nodes: EntityOut[];
  edges: RelationshipOut[];
  truncated: boolean;
}
export interface GraphStatsOut {
  entities: number;
  relationships: number;
  by_type: Record<string, number>;
  by_status: Record<string, number>;
}
export interface GraphBackendOut {
  name: string;
  availability: Availability;
  detail: string;
}

export interface RunOut {
  id: string;
  kind: string;
  state: "queued" | "running" | "succeeded" | "failed";
  dry_run: boolean;
  summary: Record<string, unknown>;
  error: string | null;
  created_at: string;
  finished_at: string | null;
}
export interface DuplicateGroupOut {
  id: string;
  record_ids: string[];
  similarity: number;
  method: string;
  status: string;
  created_at: string;
}
export interface ContradictionOut {
  id: string;
  record_a: string;
  record_b: string;
  reason: string;
  evidence: { record_id?: string; excerpt?: string }[];
  status: string;
  resolution: string | null;
  created_at: string;
}
export interface PoisonReviewItemOut {
  id: string;
  record_id: string;
  reasons: string[];
  status: string;
  created_at: string;
}

export interface EmbeddingProviderOut {
  name: string;
  kind: string;
  model: string;
  dim: number | null;
  version: string;
  availability: Availability;
  neural: boolean;
  detail: string;
}
export interface VectorStatsOut {
  rows: { owner_module: string; provider: string; model: string; dim: number; version: string; count: number }[];
  total: number;
  stale: number;
}
export interface RerankOut {
  reranker: string;
  neural: boolean;
  items: { index: number; score: number; text: string }[];
}

export type { Page };
