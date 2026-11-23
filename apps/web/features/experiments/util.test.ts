import { describe, expect, it } from "vitest";
import { formatValue, isLive, isSha256, numericMetricKeys, parseConfig, qs, splitList } from "./util";

describe("experiments util", () => {
  it("parses config objects only", () => {
    expect(parseConfig("")).toEqual({ ok: true, value: {} });
    expect(parseConfig('{"a":1}')).toEqual({ ok: true, value: { a: 1 } });
    expect(parseConfig("[1]").ok).toBe(false);
    expect(parseConfig("null").ok).toBe(false);
    expect(parseConfig("{bad").ok).toBe(false);
  });
  it("splits and dedupes lists", () => {
    expect(splitList("a, b\nb, ,c")).toEqual(["a", "b", "c"]);
  });
  it("builds query strings without empties", () => {
    expect(qs({ a: "x", b: "", c: null, d: 2 })).toBe("?a=x&d=2");
    expect(qs({})).toBe("");
  });
  it("formats values", () => {
    expect(formatValue(null)).toBe("—");
    expect(formatValue(0.123456789)).toBe("0.123457");
    expect(formatValue({ a: 1 })).toBe('{"a":1}');
  });
  it("detects live states, sha and numeric keys", () => {
    expect(isLive("running")).toBe(true);
    expect(isLive("succeeded")).toBe(false);
    expect(isSha256("a".repeat(64))).toBe(true);
    expect(isSha256("A".repeat(64))).toBe(false);
    expect(numericMetricKeys([{ b: 1, s: "x" }, { a: 2 }])).toEqual(["a", "b"]);
  });
});
