/** All network access for the learning page. Routes: CONTRACT learning_sched, learning_reports, learning_validation. */
import { ShellApiError, shellRequest } from "@/components/shell/shell-api";
import type { Page } from "@/lib/api/types";
import type {
  JobCreate, JobOut, JobRunOut, LearningReportListItem, LearningReportOut, Period, RunStatus,
  SchedulerStatusOut, ValidationStatsOut, WorkflowDefOut,
} from "./types";
import { qs } from "./util";

export const PAGE_SIZE = 20;
type Sig = AbortSignal | undefined;
const post = <T>(path: string, body?: unknown) => shellRequest<T>(path, { method: "POST", body });

export interface ErrorInfo { message: string; requestId: string | null; status: number | null; code: string | null }

export function toErrorInfo(e: unknown): ErrorInfo {
  if (e instanceof ShellApiError) return { message: e.message, requestId: e.requestId, status: e.status, code: e.code };
  return { message: e instanceof Error ? e.message : "Unexpected error", requestId: null, status: null, code: null };
}

export const learningApi = {
  me: (signal?: Sig) => shellRequest<{ permissions: string[] }>("/auth/me", { signal }),
  scheduler: (signal?: Sig) => shellRequest<SchedulerStatusOut>("/learning/scheduler", { signal }),
  workflows: (signal?: Sig) => shellRequest<WorkflowDefOut[]>("/learning/workflows", { signal }),
  jobs: (signal?: Sig) => shellRequest<JobOut[]>("/learning/jobs", { signal }),
  createJob: (body: JobCreate) => post<JobOut>("/learning/jobs", body),
  pause: (id: string) => post<JobOut>(`/learning/jobs/${id}/pause`),
  resume: (id: string) => post<JobOut>(`/learning/jobs/${id}/resume`),
  runNow: (id: string) => post<JobRunOut>(`/learning/jobs/${id}/run-now`),
  remove: (id: string) => shellRequest<void>(`/learning/jobs/${id}`, { method: "DELETE" }),
  jobRuns: (id: string, signal?: Sig) => shellRequest<Page<JobRunOut>>(`/learning/jobs/${id}/runs?limit=10`, { signal }),
  runs: (status: RunStatus | "", cursor: string | null, signal?: Sig) =>
    shellRequest<Page<JobRunOut>>(`/learning/runs${qs({ status, limit: PAGE_SIZE, cursor })}`, { signal }),
  validationStats: (signal?: Sig) => shellRequest<ValidationStatsOut>("/learning/validation/stats", { signal }),
  reports: (period: Period | "", cursor: string | null, signal?: Sig) =>
    shellRequest<Page<LearningReportListItem>>(`/learning/reports${qs({ period, limit: PAGE_SIZE, cursor })}`, { signal }),
  report: (id: string, signal?: Sig) => shellRequest<LearningReportOut>(`/learning/reports/${id}`, { signal }),
  generateReport: (period: Period) => post<LearningReportOut>("/learning/reports", { period }),
  /** Raw text/markdown, so it bypasses the JSON helper. Safe GET: no CSRF header needed. */
  exportMarkdown: async (id: string, signal?: Sig): Promise<string> => {
    const res = await fetch(`/api/v1/learning/reports/${id}/export`, { credentials: "include", headers: { Accept: "text/markdown" }, signal });
    if (!res.ok) throw new ShellApiError(res.status, "export_failed", `Export failed (${res.status})`, res.headers.get("X-Request-ID"));
    return res.text();
  },
};
