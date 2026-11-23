/** All network access for the cognitive page. Routes: CONTRACT section "cognitive". */
import { ShellApiError, shellRequest } from "@/components/shell/shell-api";
import type {
  CalibrationOut, KnowledgeLimitOut, RecognisedError, ResearchEntryCreate, ResearchEntryOut, SelfAssessmentOut,
  TraceSummaryOut, UncertaintyIn, UncertaintyOut,
} from "./types";

type Sig = AbortSignal | undefined;
const post = <T>(path: string, body: unknown) => shellRequest<T>(path, { method: "POST", body });

export interface ErrorInfo { message: string; requestId: string | null; status: number | null; code: string | null }

export function toErrorInfo(e: unknown): ErrorInfo {
  if (e instanceof ShellApiError) return { message: e.message, requestId: e.requestId, status: e.status, code: e.code };
  return { message: e instanceof Error ? e.message : "Unexpected error", requestId: null, status: null, code: null };
}

export const cognitiveApi = {
  me: (s?: Sig) => shellRequest<{ permissions: string[] }>("/auth/me", { signal: s }),
  selfAssessment: (s?: Sig) => shellRequest<SelfAssessmentOut>("/cognitive/self-assessment", { signal: s }),
  calibration: (s?: Sig) => shellRequest<CalibrationOut>("/cognitive/calibration", { signal: s }),
  errors: (s?: Sig) => shellRequest<RecognisedError[]>("/cognitive/errors?limit=50", { signal: s }),
  registry: (s?: Sig) => shellRequest<ResearchEntryOut[]>("/cognitive/research-registry", { signal: s }),
  addEntry: (b: ResearchEntryCreate) => post<ResearchEntryOut>("/cognitive/research-registry", b),
  uncertainty: (b: UncertaintyIn) => post<UncertaintyOut>("/cognitive/uncertainty", b),
  knowledgeLimits: (query: string) => post<KnowledgeLimitOut>("/cognitive/knowledge-limits", { query }),
  traceSummary: (b: { run_id?: string; task_id?: string }) => post<TraceSummaryOut>("/cognitive/trace-summary", b),
};
