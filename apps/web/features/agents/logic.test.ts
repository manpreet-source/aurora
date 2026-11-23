import { describe, expect, it } from "vitest";
import { DEFAULT_CONFIG, fmt, isActiveStatus, layoutGraph, splitList, toggle, validateDraft } from "./logic";
import type { DelegationEdge } from "./types";

const edge = (from: string, to: string, status = "delegated", id = `${from}-${to}`): DelegationEdge => ({ id, run_id: "r", from_agent: from, to_agent: to, depth: 1, status });

describe("agents logic", () => {
  it("validates keys and limits", () => {
    expect(validateDraft({ key: "Bad Key", name: "x", config: DEFAULT_CONFIG }).key).toBeTruthy();
    expect(validateDraft({ key: "good_key", name: " ", config: DEFAULT_CONFIG }).name).toBeTruthy();
    expect(validateDraft({ key: "good_key", name: "x", config: { ...DEFAULT_CONFIG, temperature: 3 } }).config).toBeTruthy();
    expect(validateDraft({ key: "good_key", name: "x", config: DEFAULT_CONFIG })).toEqual({});
  });
  it("splits and toggles lists", () => {
    expect(splitList("a, b  a,\nc")).toEqual(["a", "b", "c"]);
    expect(toggle(["b"], "a")).toEqual(["a", "b"]);
    expect(toggle(["a", "b"], "a")).toEqual(["b"]);
  });
  it("lays out levels from the entry agent and keeps unreachable nodes", () => {
    const L = layoutGraph(["sup", "a", "b", "orphan"], [edge("sup", "a"), edge("a", "b"), edge("b", "sup", "rejected_cycle")], "sup");
    const lv = Object.fromEntries(L.nodes.map((n) => [n.id, n.level]));
    expect(lv).toMatchObject({ sup: 0, a: 1, b: 2, orphan: 3 });
    expect(L.edges).toHaveLength(3);
    expect(layoutGraph([], [])).toMatchObject({ nodes: [], edges: [] });
  });
  it("never renders missing metrics as numbers", () => {
    expect(fmt.pct(null)).toBe("no data");
    expect(fmt.pct(0)).toBe("0.0%");
    expect(isActiveStatus("running")).toBe(true);
    expect(isActiveStatus("succeeded")).toBe(false);
  });
});
