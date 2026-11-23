import { describe, expect, it } from "vitest";
import type { DomainParam } from "./types";
import { fmt, parseParam } from "./util";

const p = (o: Partial<DomainParam>): DomainParam => ({ name: "x", type: "float", default: 1, min: 0, max: 10, unit: null, description: "", ...o });

describe("parseParam", () => {
  it("accepts in-range floats", () => expect(parseParam(p({}), "2.5")).toEqual({ ok: true, value: 2.5 }));
  it("rejects out-of-range and non-numeric", () => {
    expect(parseParam(p({}), "11").ok).toBe(false);
    expect(parseParam(p({}), "-1").ok).toBe(false);
    expect(parseParam(p({}), "abc").ok).toBe(false);
    expect(parseParam(p({}), "").ok).toBe(false);
  });
  it("requires whole numbers for int", () => {
    expect(parseParam(p({ type: "int" }), "2.5").ok).toBe(false);
    expect(parseParam(p({ type: "int" }), "3")).toEqual({ ok: true, value: 3 });
  });
  it("parses list[float] and bool", () => {
    expect(parseParam(p({ type: "list[float]" }), "1, 2.5 3")).toEqual({ ok: true, value: [1, 2.5, 3] });
    expect(parseParam(p({ type: "list[float]" }), "1, x").ok).toBe(false);
    expect(parseParam(p({ type: "bool" }), "true")).toEqual({ ok: true, value: true });
  });
});

describe("fmt", () => {
  it("shows null as n/a, never zero", () => expect(fmt(null)).toBe("n/a"));
  it("formats numbers", () => { expect(fmt(3)).toBe("3"); expect(fmt(0.5)).toBe("0.5"); });
});
