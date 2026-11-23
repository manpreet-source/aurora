/** Network access for the Experiment Studio. Routes: CONTRACT section 6 (experiments). */
import { shellRequest, ShellApiError } from "@/components/shell/shell-api";
import type { Page } from "@/lib/api/types";
import type {
  CompleteIn, DatasetCreate, DatasetOut, DatasetVersionCreate, DatasetVersionOut, ExperimentCreate, ExperimentOut,
  ExperimentUpdate, ProgressOut, ReproduceOut, ReproductionCheckOut, RunOut,
} from "./types";
import { qs } from "./util";

type Sig = AbortSignal | undefined;
const post = <T>(path: string, body?: unknown) => shellRequest<T>(path, { method: "POST", body });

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

export const PAGE_SIZE = 20;

export const expApi = {
  me: (signal?: Sig) => shellRequest<{ permissions: string[] }>("/auth/me", { signal }),
  list: (q: { status?: string; q?: string }, cursor: string | null, signal?: Sig) =>
    shellRequest<Page<ExperimentOut>>(`/experiments${qs({ ...q, limit: PAGE_SIZE, cursor })}`, { signal }),
  progress: (signal?: Sig) => shellRequest<ProgressOut>("/experiments/progress", { signal }),
  get: (id: string, signal?: Sig) => shellRequest<ExperimentOut>(`/experiments/${id}`, { signal }),
  create: (body: ExperimentCreate) => post<ExperimentOut>("/experiments", body),
  update: (id: string, body: ExperimentUpdate) => shellRequest<ExperimentOut>(`/experiments/${id}`, { method: "PATCH", body }),
  runs: (id: string, signal?: Sig) => shellRequest<RunOut[]>(`/experiments/${id}/runs`, { signal }),
  startRun: (id: string, seed: number, config_overrides: Record<string, unknown>) =>
    post<RunOut>(`/experiments/${id}/runs`, { seed, config_overrides }),
  complete: (id: string, body: CompleteIn) => post<ExperimentOut>(`/experiments/${id}/complete`, body),
  reproduce: (id: string) => post<ReproduceOut>(`/experiments/${id}/reproduce`),
  reproduction: (runId: string, signal?: Sig) =>
    shellRequest<ReproductionCheckOut>(`/experiments/runs/${runId}/reproduction`, { signal }),
  datasets: (signal?: Sig) => shellRequest<DatasetOut[]>("/experiments/datasets", { signal }),
  createDataset: (body: DatasetCreate) => post<DatasetOut>("/experiments/datasets", body),
  versions: (id: string, signal?: Sig) => shellRequest<DatasetVersionOut[]>(`/experiments/datasets/${id}/versions`, { signal }),
  addVersion: (id: string, body: DatasetVersionCreate) => post<DatasetVersionOut>(`/experiments/datasets/${id}/versions`, body),
};
