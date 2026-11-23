import { describe, expect, it } from "vitest";
import type { TaskDetail } from "@/lib/api/types";
import { applyStreamEvent, canCancel, canResume, clamp01, durationMs, mergeById, statusTone, storedEventToLog } from "./logic";

const base: TaskDetail = {
  id: "t1", kind: "system.noop", title: "T", status: "queued", priority: 0, progress: 0, created_by: "u",
  input: {}, result: null, error: null, attempt: 1, checkpoint: null, created_at: "", started_at: null,
  finished_at: null, updated_at: "", steps: [],
};

describe("task-history logic", () => {
  it("applies status, progress (clamped), result and error", () => {
    let t = applyStreamEvent(base, { type: "status", data: { status: "running" } });
    t = applyStreamEvent(t, { type: "progress", data: { progress: 7 } });
    t = applyStreamEvent(t, { type: "result", data: { a: 1 } });
    t = applyStreamEvent(t, { type: "error", data: { message: "boom" } });
    expect(t).toMatchObject({ status: "running", progress: 1, result: { a: 1 }, error: "boom" });
  });
  it("upserts steps in index order", () => {
    let t = applyStreamEvent(base, { type: "step", data: { index: 1, name: "b", status: "running" } });
    t = applyStreamEvent(t, { type: "step", data: { index: 0, name: "a", status: "succeeded" } });
    t = applyStreamEvent(t, { type: "step", data: { index: 1, name: "b", status: "succeeded", detail: "ok" } });
    expect(t.steps.map((s) => [s.index, s.status, s.detail])).toEqual([[0, "succeeded", null], [1, "succeeded", "ok"]]);
  });
  it("gates actions by status", () => {
    expect(canCancel("running")).toBe(true);
    expect(canCancel("succeeded")).toBe(false);
    expect(canResume("interrupted")).toBe(true);
    expect(canResume("running")).toBe(false);
  });
  it("tones, clamp, merge, duration, log", () => {
    expect(statusTone("failed")).toBe("danger");
    expect(clamp01(NaN)).toBe(0);
    expect(mergeById([{ id: "a" }], [{ id: "a" }, { id: "b" }])).toHaveLength(2);
    expect(durationMs("2026-01-01T00:00:00Z", "2026-01-01T00:00:02Z")).toBe(2000);
    expect(durationMs(null, null)).toBeNull();
    expect(storedEventToLog({ seq: 3, task_id: "t", type: "log", data: { level: "warn", message: "m" }, ts: "x" })?.message).toBe("m");
    expect(storedEventToLog({ seq: 4, task_id: "t", type: "end", data: {}, ts: "x" })).toBeNull();
  });
});
