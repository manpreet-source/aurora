import { describe, expect, it } from "vitest";
import { gapLabel, pct, plotPoints, splitLines, uncertaintyBand, UUID_RE } from "./util";

describe("cognitive util", () => {
  it("formats null honestly", () => { expect(pct(null)).toBe("n/a"); expect(pct(0.5)).toBe("50.0%"); });
  it("drops empty bins", () => {
    const pts = plotPoints([
      { lower: 0, upper: 0.5, count: 0, mean_confidence: null, accuracy: null },
      { lower: 0.5, upper: 1, count: 4, mean_confidence: 0.8, accuracy: 0.5 },
    ]);
    expect(pts).toHaveLength(1);
    expect(pts[0]).toMatchObject({ x: 0.8, y: 0.5, count: 4 });
  });
  it("labels gaps", () => {
    expect(gapLabel(null)).toBe("no gap computed");
    expect(gapLabel(0.2)).toContain("overconfident");
    expect(gapLabel(-0.2)).toContain("underconfident");
    expect(gapLabel(0.01)).toBe("well matched");
  });
  it("bands uncertainty", () => { expect(uncertaintyBand(0.1)).toBe("low"); expect(uncertaintyBand(0.5)).toBe("moderate"); expect(uncertaintyBand(0.9)).toBe("high"); });
  it("splits lines", () => { expect(splitLines(" a \n\n b ")).toEqual(["a", "b"]); });
  it("validates uuid", () => { expect(UUID_RE.test("not-a-uuid")).toBe(false); expect(UUID_RE.test("123e4567-e89b-12d3-a456-426614174000")).toBe(true); });
});
