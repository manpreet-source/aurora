/**
 * All network access for the Research Laboratory. Routes: CONTRACT research_sources, research_lab, research_reports.
 * Types mirror backend/aurora/contracts/research_{sources,lab,reports}.py.
 */
import { shellRequest, ShellApiError } from "@/components/shell/shell-api";
import type { Page } from "@/lib/api/types";

export const PAGE_SIZE = 25;

export type SourceName = "arxiv" | "crossref" | "openalex" | "pubmed";
export const SOURCE_NAMES: readonly SourceName[] = ["arxiv", "crossref", "openalex", "pubmed"];
export type SourceStatus = "ok" | "cached" | "offline" | "rate_limited" | "blocked" | "error" | "disabled";
export type Availability = "available" | "simulation" | "unverified" | "not_configured" | "unavailable";
export type VerificationStatus = "verified" | "published" | "hypothesis" | "experimental" | "unresolved";
export type HypothesisOrigin = "published" | "aurora_generated" | "user";
export type ProjectStatus = "active" | "archived";
export type ReportStatus = "generated" | "integrity_failed" | "empty";

export interface SourceHealth {
  source: SourceName;
  availability: Availability;
  live_verified: boolean;
  rate_limit_per_second: number;
  cache_entries: number;
  detail: string;
}
export interface SourceRecord {
  source: SourceName;
  external_id: string;
  title: string;
  authors: string[];
  abstract: string;
  published_date: string | null;
  doi: string | null;
  url: string | null;
  venue: string | null;
  license: string | null;
  attribution: string;
  cited_by_count: number | null;
  retrieved_at: string;
}
export interface SourceError {
  source: SourceName;
  status: SourceStatus;
  detail: string;
  retry_after_seconds: number | null;
}
export interface SourceSearchIn {
  query: string;
  sources: SourceName[];
  limit: number;
  year_from?: number | null;
  year_to?: number | null;
}
export interface SourceSearchOut {
  query: string;
  results: SourceRecord[];
  errors: SourceError[];
  from_cache: SourceName[];
}
export interface SearchPreviewOut {
  records: SourceRecord[];
  errors: Array<Record<string, unknown>>;
}

export interface ProjectCreate {
  title: string;
  objective: string;
  domain?: string;
  methodology?: string;
  tags?: string[];
}
export type ProjectUpdate = Partial<ProjectCreate> & { status?: ProjectStatus };
export interface ProjectOut {
  id: string;
  title: string;
  objective: string;
  domain: string;
  methodology: string;
  status: ProjectStatus;
  tags: string[];
  paper_count: number;
  hypothesis_count: number;
  note_count: number;
  created_by: string;
  created_at: string;
  updated_at: string;
}
export interface PaperCreate {
  title: string;
  authors?: string[];
  abstract?: string;
  published_date?: string | null;
  doi?: string | null;
  url?: string | null;
  venue?: string | null;
}
export interface PaperOut {
  id: string;
  project_id: string;
  title: string;
  authors: string[];
  abstract: string;
  published_date: string | null;
  doi: string | null;
  url: string | null;
  venue: string | null;
  license: string | null;
  source: SourceName | null;
  external_id: string | null;
  attribution: string;
  verification: VerificationStatus;
  retrieved_at: string | null;
  added_by: string;
  created_at: string;
}
export interface CitationOut {
  id: string;
  project_id: string;
  citing_paper_id: string;
  cited_paper_id: string;
  context: string | null;
  created_at: string;
}
export interface NoteOut {
  id: string;
  project_id: string;
  paper_id: string | null;
  hypothesis_id: string | null;
  body: string;
  created_by: string;
  created_at: string;
  updated_at: string;
}
export interface ComparisonRow {
  field: string;
  values: Record<string, unknown>;
  agree: boolean | null;
}
export interface ComparisonOut {
  paper_ids: string[];
  rows: ComparisonRow[];
  shared_terms: string[];
  notes: string[];
}
export interface EvidenceLink {
  kind: string;
  ref: string;
  description: string;
}
export interface HypothesisCreate {
  statement: string;
  origin: HypothesisOrigin;
  rationale?: string;
  source_paper_id?: string | null;
  generated_by_agent?: string | null;
}
export interface HypothesisOut {
  id: string;
  project_id: string;
  statement: string;
  origin: HypothesisOrigin;
  status: VerificationStatus;
  rationale: string;
  source_paper_id: string | null;
  generated_by_agent: string | null;
  evidence: EvidenceLink[];
  status_history: Array<Record<string, unknown>>;
  reviewed_by: string | null;
  created_by: string;
  created_at: string;
  updated_at: string;
}
export interface ReportSection {
  key: string;
  title: string;
  markdown: string;
  record_refs: string[];
  empty: boolean;
}
export interface CitationCheckOut {
  ok: boolean;
  checked: number;
  unknown_citations: string[];
  detail: string;
}
export interface ReportOut {
  id: string;
  project_id: string;
  title: string;
  status: ReportStatus;
  sections: ReportSection[];
  citation_check: CitationCheckOut;
  generated_from: Record<string, number>;
  created_by: string;
  created_at: string;
}
export interface ReportListItem {
  id: string;
  project_id: string;
  title: string;
  status: ReportStatus;
  created_at: string;
}

export interface ErrorInfo {
  message: string;
  requestId: string | null;
  status: number | null;
  code: string | null;
}

/** Accepts ShellApiError, the lib/api ApiError (same field names) or any Error. */
export function toErrorInfo(e: unknown): ErrorInfo {
  if (e instanceof ShellApiError) return { message: e.message, requestId: e.requestId, status: e.status, code: e.code };
  if (typeof e === "object" && e !== null && "message" in e) {
    const o = e as { message: unknown; requestId?: unknown; status?: unknown; code?: unknown };
    return {
      message: String(o.message),
      requestId: typeof o.requestId === "string" ? o.requestId : null,
      status: typeof o.status === "number" ? o.status : null,
      code: typeof o.code === "string" ? o.code : null,
    };
  }
  return { message: "Unexpected error", requestId: null, status: null, code: null };
}

export function qs(params: Record<string, string | number | null | undefined>): string {
  const u = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) if (v !== undefined && v !== null && v !== "") u.set(k, String(v));
  const s = u.toString();
  return s ? `?${s}` : "";
}

const R = "/research";
type Sig = AbortSignal | undefined;

export const researchApi = {
  me: (signal?: Sig) => shellRequest<{ permissions: string[] }>("/auth/me", { signal }),

  sources: (signal?: Sig) => shellRequest<SourceHealth[]>(`${R}/sources`, { signal }),
  searchSources: (body: SourceSearchIn) => shellRequest<SourceSearchOut>(`${R}/sources/search`, { method: "POST", body }),

  projects: (q: { status?: string; q?: string }, cursor: string | null, signal?: Sig) =>
    shellRequest<Page<ProjectOut>>(`${R}/projects${qs({ ...q, limit: PAGE_SIZE, cursor })}`, { signal }),
  project: (id: string, signal?: Sig) => shellRequest<ProjectOut>(`${R}/projects/${id}`, { signal }),
  createProject: (body: ProjectCreate) => shellRequest<ProjectOut>(`${R}/projects`, { method: "POST", body }),
  updateProject: (id: string, body: ProjectUpdate) => shellRequest<ProjectOut>(`${R}/projects/${id}`, { method: "PATCH", body }),

  papers: (id: string, cursor: string | null, signal?: Sig) =>
    shellRequest<Page<PaperOut>>(`${R}/projects/${id}/papers${qs({ limit: PAGE_SIZE, cursor })}`, { signal }),
  addPaper: (id: string, body: PaperCreate) => shellRequest<PaperOut>(`${R}/projects/${id}/papers`, { method: "POST", body }),
  importPapers: (id: string, items: Array<[SourceName, string]>) =>
    shellRequest<PaperOut[]>(`${R}/projects/${id}/papers/import`, { method: "POST", body: { items } }),
  searchPreview: (id: string, body: { query: string; sources: SourceName[]; limit: number }) =>
    shellRequest<SearchPreviewOut>(`${R}/projects/${id}/papers/search-preview`, { method: "POST", body }),
  removePaper: (paperId: string) => shellRequest<void>(`${R}/papers/${paperId}`, { method: "DELETE" }),

  citations: (id: string, signal?: Sig) => shellRequest<CitationOut[]>(`${R}/projects/${id}/citations`, { signal }),
  addCitation: (id: string, body: { citing_paper_id: string; cited_paper_id: string; context?: string | null }) =>
    shellRequest<CitationOut>(`${R}/projects/${id}/citations`, { method: "POST", body }),

  notes: (id: string, signal?: Sig) => shellRequest<NoteOut[]>(`${R}/projects/${id}/notes`, { signal }),
  addNote: (id: string, body: { body: string; paper_id?: string | null; hypothesis_id?: string | null }) =>
    shellRequest<NoteOut>(`${R}/projects/${id}/notes`, { method: "POST", body }),
  updateNote: (noteId: string, body: string) => shellRequest<NoteOut>(`${R}/notes/${noteId}`, { method: "PATCH", body: { body } }),
  removeNote: (noteId: string) => shellRequest<void>(`${R}/notes/${noteId}`, { method: "DELETE" }),

  compare: (id: string, paper_ids: string[]) => shellRequest<ComparisonOut>(`${R}/projects/${id}/compare`, { method: "POST", body: { paper_ids } }),

  hypotheses: (id: string, f: { status?: string; origin?: string }, signal?: Sig) =>
    shellRequest<HypothesisOut[]>(`${R}/projects/${id}/hypotheses${qs(f)}`, { signal }),
  addHypothesis: (id: string, body: HypothesisCreate) => shellRequest<HypothesisOut>(`${R}/projects/${id}/hypotheses`, { method: "POST", body }),
  setHypothesisStatus: (hid: string, body: { status: VerificationStatus; note: string; evidence: EvidenceLink[] }) =>
    shellRequest<HypothesisOut>(`${R}/hypotheses/${hid}/status`, { method: "POST", body }),
  reviewRequest: (id: string) => shellRequest<{ review_item_id: string; status: string }>(`${R}/projects/${id}/review-request`, { method: "POST" }),

  reports: (projectId: string, cursor: string | null, signal?: Sig) =>
    shellRequest<Page<ReportListItem>>(`${R}/reports${qs({ project_id: projectId, limit: PAGE_SIZE, cursor })}`, { signal }),
  report: (id: string, signal?: Sig) => shellRequest<ReportOut>(`${R}/reports/${id}`, { signal }),
  createReport: (body: { project_id: string; title?: string | null }) => shellRequest<ReportOut>(`${R}/reports`, { method: "POST", body }),
  checkCitations: (id: string) => shellRequest<CitationCheckOut>(`${R}/reports/${id}/check-citations`, { method: "POST" }),
  removeReport: (id: string) => shellRequest<void>(`${R}/reports/${id}`, { method: "DELETE" }),
};

/** Raw download (md|pdf). Throws ErrorInfo-compatible errors; integrity_failed reports are refused by the server. */
export async function downloadReport(id: string, format: "md" | "pdf"): Promise<{ blob: Blob; filename: string }> {
  const res = await fetch(`/api/v1${R}/reports/${id}/export${qs({ format })}`, { credentials: "include" });
  if (!res.ok) {
    let message = `Export failed (${res.status})`;
    let code = "http_error";
    let requestId = res.headers.get("X-Request-ID");
    try {
      const b = (await res.json()) as { error?: { code?: string; message?: string; request_id?: string } };
      message = b.error?.message ?? message;
      code = b.error?.code ?? code;
      requestId = b.error?.request_id ?? requestId;
    } catch {
      // non-JSON body; keep generic message
    }
    throw new ShellApiError(res.status, code, message, requestId);
  }
  const cd = res.headers.get("Content-Disposition") ?? "";
  const m = /filename="?([^";]+)"?/.exec(cd);
  return { blob: await res.blob(), filename: m?.[1] ?? `report-${id}.${format}` };
}
