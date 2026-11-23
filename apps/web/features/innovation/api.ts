/**
 * All network access for the Innovation Lab. Routes: CONTRACT innovation (+ sandbox read routes).
 * Types mirror backend/aurora/contracts/innovation.py and sandbox.py.
 */
import { shellRequest, ShellApiError } from "@/components/shell/shell-api";
import type { Page } from "@/lib/api/types";

export const PAGE_SIZE = 100;

export type IdeaStage =
  | "idea" | "feasibility" | "research" | "design" | "prototype" | "testing" | "evaluation"
  | "human_review" | "approved_release" | "rejected" | "archived";
export type ArtifactKind = "note" | "design" | "code" | "tests" | "report" | "data";
export const ARTIFACT_KINDS: readonly ArtifactKind[] = ["note", "design", "code", "tests", "report", "data"];

export interface IdeaOut {
  id: string;
  title: string;
  description: string;
  domain: string;
  stage: IdeaStage;
  generated_by_agent: string | null;
  artifact_count: number;
  sandbox_run_ids: string[];
  last_test_passed: boolean | null;
  evaluation: Record<string, unknown> | null;
  reviewed_by: string | null;
  release_record_id: string | null;
  created_by: string;
  created_at: string;
  updated_at: string;
}
export interface IdeaCreate { title: string; description: string; domain?: string }
export interface AdvanceIn { to_stage: IdeaStage; notes?: string; evaluation?: Record<string, unknown> | null }
export interface ArtifactCreate { kind: ArtifactKind; name: string; content: string; language?: string | null }
export interface ArtifactOut {
  id: string;
  idea_id: string;
  kind: ArtifactKind;
  name: string;
  language: string | null;
  size: number;
  sha256: string;
  object_id: string | null;
  created_by: string;
  created_at: string;
}
export interface PrototypeRunIn {
  code_artifact_id: string;
  tests_artifact_id?: string | null;
  isolation: "best_effort" | "strict";
  approval_id?: string | null;
}
export interface ReviewDecisionIn { decision: "approve" | "reject"; note: string; approval_id?: string | null }
export interface ReleaseRecordOut {
  id: string;
  idea_id: string;
  approved_by: string;
  note: string;
  artifact_hashes: Record<string, string>;
  deploys_nothing: boolean;
  created_at: string;
}

export type RunStatus = "queued" | "running" | "succeeded" | "failed" | "timeout" | "refused" | "error";
export interface GuaranteeReport {
  scrubbed_env: boolean;
  temp_workspace: boolean;
  cpu_time_limit: boolean;
  memory_limit: boolean;
  wall_timeout: boolean;
  network_disabled: boolean;
  filesystem_isolated: boolean;
  process_isolated: boolean;
  notes: string[];
}
export interface StaticFinding { tool: string; rule: string; severity: string; line: number | null; message: string }
export interface StaticAnalysisOut { tools_run: string[]; tools_unavailable: string[]; findings: StaticFinding[]; blocked: boolean }
export interface RunTestSummary { total: number; passed: number; failed: number; errors: number; details: Array<Record<string, unknown>> }
export interface SandboxRunOut {
  id: string;
  status: RunStatus;
  backend: string;
  isolation_requested: string;
  guarantees: GuaranteeReport;
  exit_code: number | null;
  stdout: string;
  stderr: string;
  duration_ms: number;
  timed_out: boolean;
  tests: RunTestSummary | null;
  static_analysis: StaticAnalysisOut | null;
  artifacts: string[];
  refused_reason: string | null;
  purpose: string;
  code_sha256: string;
  created_by: string;
  created_at: string;
  finished_at: string | null;
}
export interface SandboxArtifactOut { name: string; size: number; sha256: string; content_type: string }
export interface SandboxCapabilities {
  backends: Array<{ name: string; availability: string; detail: string; guarantees: GuaranteeReport }>;
  languages: string[];
  static_tools: Record<string, boolean>;
  statement: string;
}

export interface ErrorInfo { message: string; requestId: string | null; status: number | null; code: string | null }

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

type Sig = AbortSignal | undefined;
const BASE = "/api/v1";

/** Fetch a raw (non-JSON) body; errors keep the request id. Content is shown as text, never as HTML. */
async function rawFetch(path: string, signal?: Sig): Promise<Response> {
  const res = await fetch(BASE + path, { credentials: "include", signal });
  if (!res.ok) {
    let message = `Request failed (${res.status})`;
    let code = "http_error";
    try {
      const b = (await res.json()) as { error?: { code?: string; message?: string } };
      message = b.error?.message ?? message;
      code = b.error?.code ?? code;
    } catch {
      // non-JSON error body: keep generic message
    }
    throw new ShellApiError(res.status, code, message, res.headers.get("X-Request-ID"));
  }
  return res;
}

export const innovationApi = {
  me: (signal?: Sig) => shellRequest<{ user: { id: string }; permissions: string[] }>("/auth/me", { signal }),
  ideas: (q: string, cursor: string | null, signal?: Sig) =>
    shellRequest<Page<IdeaOut>>(`/innovation/ideas${qs({ limit: PAGE_SIZE, cursor, q: q.trim() || null })}`, { signal }),
  idea: (id: string, signal?: Sig) => shellRequest<IdeaOut>(`/innovation/ideas/${id}`, { signal }),
  create: (body: IdeaCreate) => shellRequest<IdeaOut>("/innovation/ideas", { method: "POST", body }),
  advance: (id: string, body: AdvanceIn) => shellRequest<IdeaOut>(`/innovation/ideas/${id}/advance`, { method: "POST", body }),
  artifacts: (id: string, signal?: Sig) => shellRequest<ArtifactOut[]>(`/innovation/ideas/${id}/artifacts`, { signal }),
  addArtifact: (id: string, body: ArtifactCreate) => shellRequest<ArtifactOut>(`/innovation/ideas/${id}/artifacts`, { method: "POST", body }),
  artifactContent: async (artifactId: string, signal?: Sig) => (await rawFetch(`/innovation/artifacts/${artifactId}/content`, signal)).text(),
  prototypeRun: (id: string, body: PrototypeRunIn) => shellRequest<SandboxRunOut>(`/innovation/ideas/${id}/prototype-run`, { method: "POST", body }),
  review: (id: string, body: ReviewDecisionIn) => shellRequest<IdeaOut>(`/innovation/ideas/${id}/review`, { method: "POST", body }),
  releaseRecord: (id: string, signal?: Sig) => shellRequest<ReleaseRecordOut>(`/innovation/ideas/${id}/release-record`, { signal }),
  run: (id: string, signal?: Sig) => shellRequest<SandboxRunOut>(`/sandbox/runs/${id}`, { signal }),
  runArtifacts: (id: string, signal?: Sig) => shellRequest<SandboxArtifactOut[]>(`/sandbox/runs/${id}/artifacts`, { signal }),
  runArtifactBlob: async (id: string, name: string, signal?: Sig) =>
    (await rawFetch(`/sandbox/runs/${id}/artifacts/${encodeURIComponent(name)}`, signal)).blob(),
  sandboxCapabilities: (signal?: Sig) => shellRequest<SandboxCapabilities>("/sandbox/capabilities", { signal }),
};
