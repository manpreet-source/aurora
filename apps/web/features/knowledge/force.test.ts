import { describe, expect, it } from "vitest";
import { forceLayout } from "./force";

const nodes = ["a", "b", "c", "d"].map((id) => ({ id }));
const links = [{ source: "a", target: "b" }, { source: "b", target: "c" }, { source: "x", target: "a" }];

describe("forceLayout", () => {
  it("returns nothing for no nodes and the centre for one", () => {
    expect(forceLayout([], [], 100, 100).size).toBe(0);
    expect(forceLayout([{ id: "a" }], [], 100, 60).get("a")).toEqual({ x: 50, y: 30 });
  });
  it("is deterministic, bounded and finite; ignores links to unknown nodes", () => {
    const p1 = forceLayout(nodes, links, 400, 300);
    const p2 = forceLayout(nodes, links, 400, 300);
    expect([...p1]).toEqual([...p2]);
    for (const p of p1.values()) {
      expect(Number.isFinite(p.x) && Number.isFinite(p.y)).toBe(true);
      expect(p.x).toBeGreaterThanOrEqual(16);
      expect(p.x).toBeLessThanOrEqual(384);
    }
  });
  it("separates nodes (no overlap) and pulls linked nodes closer than unlinked", () => {
    const p = forceLayout(nodes, links, 400, 300);
    const dist = (a: string, b: string) => Math.hypot(p.get(a)!.x - p.get(b)!.x, p.get(a)!.y - p.get(b)!.y);
    expect(dist("a", "b")).toBeGreaterThan(5);
    expect(dist("a", "b")).toBeLessThan(dist("a", "d"));
  });
});
