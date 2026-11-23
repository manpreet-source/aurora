import { describe, expect, it } from "vitest";
import { bucketsToCsv, errorRate, fillDays, niceMax } from "./model";

describe("analytics model", () => {
  it("fills missing days with zeros", () => {
    const now = Date.parse("2026-11-19T12:00:00Z");
    const out = fillDays([{ day: "2026-11-18", requests: 3, tokens: 10, cost_usd: 0.1 }], 3, now);
    expect(out.map((p) => p.day)).toEqual(["2026-11-17", "2026-11-18", "2026-11-19"]);
    expect(out.map((p) => p.requests)).toEqual([0, 3, 0]);
  });
  it("error rate is null with no requests", () => {
    expect(errorRate({ requests: 0, errors: 0 })).toBeNull();
    expect(errorRate({ requests: 4, errors: 1 })).toBe(0.25);
  });
  it("niceMax rounds up", () => {
    expect(niceMax(0)).toBe(1);
    expect(niceMax(37)).toBe(50);
    expect(niceMax(100)).toBe(100);
  });
  it("csv escapes and neutralises formulas", () => {
    const csv = bucketsToCsv([{ key: "=cmd,x", requests: 1, errors: 0, prompt_tokens: 1, completion_tokens: 2, cost_usd: 0, avg_latency_ms: 5, p95_latency_ms: null }]);
    expect(csv.split("\n")[1]).toBe(`"'=cmd,x",1,0,1,2,0,5,`);
  });
});
