import { describe, expect, it } from "vitest";
import type { IdeaOut } from "./api";
import { advanceBody, advanceTargets, groupByStage, has, parseEvaluation, reviewBlocker, formatBytes } from "./util";

const idea = (o: Partial<IdeaOut> = {}): IdeaOut => ({
  id: "i1", title: "t", description: "d", domain: "", stage: "idea", generated_by_agent: null, artifact_count: 0,
  sandbox_run_ids: [], last_test_passed: null, evaluation: null, reviewed_by: null, release_record_id: null,
  created_by: "u1", created_at: "", updated_at: "", ...o,
});

describe("innovation util", () => {
  it("never offers the release approval as an advance target", () => {
    expect(advanceTargets("evaluation")).toEqual(["human_review", "rejected", "archived"]);
    expect(advanceTargets("human_review")).toEqual(["rejected", "archived"]);
    expect(advanceTargets("idea")).not.toContain("approved_release");
    expect(advanceTargets("approved_release")).toEqual([]);
  });
  it("groups ideas by stage", () => {
    const g = groupByStage([idea({ stage: "design" }), idea({ id: "i2", stage: "rejected" })]);
    expect(g.design).toHaveLength(1);
    expect(g.rejected).toHaveLength(1);
    expect(g.idea).toHaveLength(0);
  });
  it("validates evaluation JSON", () => {
    expect(parseEvaluation("").value).toBeNull();
    expect(parseEvaluation("[1]").error).not.toBeNull();
    expect(parseEvaluation("{bad").error).not.toBeNull();
    expect(parseEvaluation('{"a":1}').value).toEqual({ a: 1 });
  });
  it("only sends evaluation when advancing to evaluation", () => {
    expect(advanceBody("design", " n ", '{"a":1}').body).toEqual({ to_stage: "design", notes: "n" });
    expect(advanceBody("evaluation", "", '{"a":1}').body?.evaluation).toEqual({ a: 1 });
    expect(advanceBody("evaluation", "", "x").error).not.toBeNull();
  });
  it("blocks self-review and wrong stage", () => {
    const p = ["innovation:approve"];
    expect(reviewBlocker(idea({ stage: "design" }), p, "u2")).not.toBeNull();
    expect(reviewBlocker(idea({ stage: "human_review" }), p, "u1")).toMatch(/different person/);
    expect(reviewBlocker(idea({ stage: "human_review" }), [], "u2")).toMatch(/innovation:approve/);
    expect(reviewBlocker(idea({ stage: "human_review" }), p, "u2")).toBeNull();
  });
  it("formats bytes", () => {
    expect(formatBytes(10)).toBe("10 B");
    expect(formatBytes(2048)).toBe("2.0 KB");
  });
  it("treats the owner wildcard as holding every permission", () => {
    expect(has(["*"], "innovation:read")).toBe(true);
    expect(has(["innovation:read"], "innovation:read")).toBe(true);
    expect(has(["innovation:read"], "innovation:write")).toBe(false);
    expect(has(null, "innovation:read")).toBe(false);
  });
});
