import { describe, expect, it } from "vitest";
import { fmtCost, fmtDuration, fmtTime, intOrNull, qs, runTone, scheduleText, sumCost } from "./util";

describe("learning util", () => {
  it("builds query strings", () => expect(qs({ a: "x", b: "", c: null, d: 2 })).toBe("?a=x&d=2"));
  it("never invents times", () => {
    expect(fmtTime(null)).toBe("—");
    expect(fmtTime("garbage")).toBe("—");
    expect(fmtTime("2026-01-02T03:04:05Z")).toBe("2026-01-02 03:04 UTC");
  });
  it("cost unknown stays unknown", () => {
    expect(fmtCost(null)).toBe("—");
    expect(fmtCost(0.5)).toBe("$0.5000");
    expect(sumCost([{ cost_usd: 1 }, { cost_usd: null }, { cost_usd: 2 }])).toEqual({ total: 3, known: 2, unknown: 1 });
  });
  it("durations", () => {
    expect(fmtDuration(null, null)).toBe("—");
    expect(fmtDuration("2026-01-01T00:00:00Z", "2026-01-01T00:00:02Z")).toBe("2.0 s");
  });
  it("schedule text", () => {
    expect(scheduleText({ cadence: "weekly", interval_minutes: null, hour_utc: 2, weekday: 0, day_of_month: null })).toBe("Mondays at 02:00 UTC");
    expect(scheduleText({ cadence: "manual", interval_minutes: null, hour_utc: 2, weekday: null, day_of_month: null })).toBe("Manual only");
  });
  it("tones and ints", () => {
    expect(runTone("failed")).toBe("danger");
    expect(runTone("skipped_budget")).toBe("warm");
    expect(intOrNull("")).toBeNull();
    expect(intOrNull("3")).toBe(3);
    expect(intOrNull("-1")).toBeNull();
  });
});
