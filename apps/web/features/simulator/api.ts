/** Network access for the Reality Simulator. Routes: docs/CONTRACT.md (sim_core, sim_domains). */
import { shellRequest, ShellApiError } from "@/components/shell/shell-api";
import type { Page } from "@/lib/api/types";
import type {
  CompareRunsOut, ScenarioCreate, ScenarioOut, SeriesOut, SimDomainOut, SimEngineStatusOut, SimRunOut, ValidateScenarioOut,
} from "./types";

type Sig = AbortSignal | undefined;
export const PAGE_SIZE = 20;

export interface ErrorInfo { message: string; requestId: string | null; status: number | null }
export function toErrorInfo(e: unknown): ErrorInfo {
  if (e instanceof ShellApiError) return { message: e.message, requestId: e.requestId, status: e.status };
  return { message: e instanceof Error ? e.message : "Unexpected error", requestId: null, status: null };
}

export function qs(params: Record<string, string | number | null | undefined>): string {
  const u = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) if (v !== undefined && v !== null && v !== "") u.set(k, String(v));
  const s = u.toString();
  return s ? `?${s}` : "";
}

export const simApi = {
  me: (signal?: Sig) => shellRequest<{ permissions: string[] }>("/auth/me", { signal }),
  status: (signal?: Sig) => shellRequest<SimEngineStatusOut>("/simulation/status", { signal }),
  domains: (signal?: Sig) => shellRequest<SimDomainOut[]>("/simulation/domains", { signal }),
  scenarios: (q: { domain?: string; q?: string }, cursor: string | null, signal?: Sig) =>
    shellRequest<Page<ScenarioOut>>(`/simulation/scenarios${qs({ ...q, limit: PAGE_SIZE, cursor })}`, { signal }),
  validate: (body: ScenarioCreate) => shellRequest<ValidateScenarioOut>("/simulation/scenarios/validate", { method: "POST", body }),
  create: (body: ScenarioCreate) => shellRequest<ScenarioOut>("/simulation/scenarios", { method: "POST", body }),
  remove: (id: string) => shellRequest<void>(`/simulation/scenarios/${id}`, { method: "DELETE" }),
  run: (id: string, seed: number, async_task: boolean) =>
    shellRequest<SimRunOut>(`/simulation/scenarios/${id}/runs`, { method: "POST", body: { seed, overrides: {}, async_task } }),
  runs: (q: { scenario_id?: string; domain?: string; state?: string }, cursor: string | null, signal?: Sig) =>
    shellRequest<Page<SimRunOut>>(`/simulation/runs${qs({ ...q, limit: PAGE_SIZE, cursor })}`, { signal }),
  getRun: (id: string, signal?: Sig) => shellRequest<SimRunOut>(`/simulation/runs/${id}`, { signal }),
  series: (id: string, signal?: Sig) => shellRequest<SeriesOut>(`/simulation/runs/${id}/series`, { signal }),
  compare: (run_ids: string[]) => shellRequest<CompareRunsOut>("/simulation/runs/compare", { method: "POST", body: { run_ids } }),
};

/** Downloads the raw export (the server sets the content type); the file is saved by the browser. */
export async function downloadExport(id: string, format: "csv" | "json", part = "auto"): Promise<void> {
  const res = await fetch(`/api/v1/simulation/runs/${id}/export${qs({ format, part })}`, { credentials: "include" });
  if (!res.ok) throw new ShellApiError(res.status, "export_failed", `Export failed (${res.status})`, res.headers.get("X-Request-ID"));
  const url = URL.createObjectURL(await res.blob());
  const a = document.createElement("a");
  a.href = url;
  a.download = `sim-run-${id}.${format}`;
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(url);
}
