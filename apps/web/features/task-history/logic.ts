import type { BadgeTone } from "@/components/ui";
import type { TaskDetail, TaskEventOut, TaskStatus, TaskStreamEvent } from "@/lib/api/types";

export const ALL_STATUSES: TaskStatus[] = [
  "queued", "running", "waiting_approval", "paused", "succeeded", "failed", "cancelled", "interrupted",
];

export const STATUS_LABEL: Record<string, string> = {
  queued: "Queued",
  running: "Running",
  waiting_approval: "Waiting for approval",
  paused: "Paused",
  succeeded: "Succeeded",
  failed: "Failed",
  cancelled: "Cancelled",
  interrupted: "Interrupted",
};

export const statusLabel = (s: string): string => STATUS_LABEL[s] ?? s;

export function statusTone(s: string): BadgeTone {
  switch (s) {
    case "succeeded": return "ok";
    case "running": return "accent";
    case "failed": return "danger";
    case "waiting_approval":
    case "paused":
    case "interrupted": return "warm";
    default: return "neutral";
  }
}

/** Statuses the backend can still move forward on its own (worth polling/streaming). */
export const isActive = (s: string): boolean => s === "queued" || s === "running" || s === "waiting_approval";
export const canCancel = (s: string): boolean => isActive(s) || s === "paused";
export const canResume = (s: string): boolean => s === "paused" || s === "interrupted" || s === "failed";

export interface LogLine {
  key: string;
  ts: string | null;
  level: string;
  message: string;
}

/** Fold one live event into the task detail. Pure; unknown event types leave the task unchanged. */
export function applyStreamEvent(task: TaskDetail, ev: TaskStreamEvent): TaskDetail {
  switch (ev.type) {
    case "status":
      return { ...task, status: ev.data.status };
    case "progress":
      return { ...task, progress: clamp01(ev.data.progress) };
    case "step": {
      const { index, name, status, detail } = ev.data;
      const now = new Date().toISOString();
      const steps = [...task.steps];
      const i = steps.findIndex((s) => s.index === index);
      const prev = i >= 0 ? steps[i] : undefined;
      const next = {
        index,
        name,
        status,
        detail: detail ?? prev?.detail ?? null,
        started_at: prev?.started_at ?? (status === "pending" ? null : now),
        finished_at: ["succeeded", "failed", "skipped", "cancelled"].includes(status) ? (prev?.finished_at ?? now) : null,
      };
      if (i >= 0) steps[i] = next;
      else steps.push(next);
      steps.sort((a, b) => a.index - b.index);
      return { ...task, steps };
    }
    case "result":
      return { ...task, result: ev.data };
    case "error":
      return { ...task, error: ev.data.message };
    default:
      return task;
  }
}

export const clamp01 = (n: number): number => (Number.isFinite(n) ? Math.min(1, Math.max(0, n)) : 0);

/** Turn stored/live events into human log lines (only log/error/status/step/result carry text). */
export function eventToLog(type: string, data: Record<string, unknown>, ts: string | null, key: string): LogLine | null {
  const str = (v: unknown): string => (typeof v === "string" ? v : "");
  switch (type) {
    case "log": return { key, ts, level: str(data.level) || "info", message: str(data.message) };
    case "error": return { key, ts, level: "error", message: str(data.message) || "Task error" };
    case "status": return { key, ts, level: "info", message: `Status: ${statusLabel(str(data.status))}` };
    case "step": return { key, ts, level: "info", message: `Step ${String(data.index)} "${str(data.name)}": ${str(data.status)}${data.detail ? ` (${str(data.detail)})` : ""}` };
    case "progress": return data.message ? { key, ts, level: "info", message: `${Math.round(clamp01(Number(data.progress)) * 100)}% ${str(data.message)}` } : null;
    case "result": return { key, ts, level: "info", message: "Result received" };
    default: return null;
  }
}

export const storedEventToLog = (e: TaskEventOut): LogLine | null => eventToLog(e.type, e.data, e.ts, `s${e.seq}`);

/** Merge list pages without duplicates, keeping first occurrence order. */
export function mergeById<T extends { id: string }>(a: T[], b: T[]): T[] {
  const seen = new Set(a.map((x) => x.id));
  return [...a, ...b.filter((x) => !seen.has(x.id))];
}

export function durationMs(startedAt: string | null, finishedAt: string | null, now = Date.now()): number | null {
  if (!startedAt) return null;
  const s = Date.parse(startedAt);
  const f = finishedAt ? Date.parse(finishedAt) : now;
  return Number.isNaN(s) || Number.isNaN(f) ? null : Math.max(0, f - s);
}
