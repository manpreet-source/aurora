import { describe, expect, it } from "vitest";
import { parseTags, qs, truncate, trustPercent } from "./util";

describe("knowledge util", () => {
  it("parses tags", () => expect(parseTags(" a, b\na,, ")).toEqual(["a", "b"]));
  it("truncates", () => expect(truncate("abcdef", 3)).toBe("abc…"));
  it("clamps trust", () => expect(trustPercent(1.4)).toBe("100%"));
  it("builds query strings and skips empties", () => expect(qs({ a: "x", b: "", c: null, d: 2 })).toBe("?a=x&d=2"));
});

import { availabilityTone, typeCounts } from "./util";
describe("knowledge util ext", () => {
  it("maps availability to tones", () => {
    expect(availabilityTone("available")).toBe("ok");
    expect(availabilityTone("unavailable")).toBe("danger");
    expect(availabilityTone("simulation")).toBe("warm");
  });
  it("counts types by frequency", () => expect(typeCounts([{ type: "b" }, { type: "a" }, { type: "b" }])).toEqual([["b", 2], ["a", 1]]));
});
