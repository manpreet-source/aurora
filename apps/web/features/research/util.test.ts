import { describe, expect, it } from "vitest";
import { authorsLine, doiHref, evidenceProblem, has, safeHref, splitTags, VERIFICATION, VERIFICATION_ORDER } from "./util";
import { qs, toErrorInfo } from "./api";

describe("research util", () => {
  it("keeps five distinct verification statuses", () => {
    expect(VERIFICATION_ORDER).toHaveLength(5);
    expect(new Set(VERIFICATION_ORDER.map((s) => VERIFICATION[s].label)).size).toBe(5);
  });
  it("requires non-paper evidence for verified", () => {
    expect(evidenceProblem("verified", [])).not.toBeNull();
    expect(evidenceProblem("verified", [{ kind: "paper", ref: "p1", description: "" }])).not.toBeNull();
    expect(evidenceProblem("verified", [{ kind: "experiment", ref: "e1", description: "" }])).toBeNull();
    expect(evidenceProblem("experimental", [])).toBeNull();
  });
  it("only allows http(s) links", () => {
    expect(safeHref("javascript:alert(1)")).toBeNull();
    expect(safeHref("https://arxiv.org/abs/1")).toBe("https://arxiv.org/abs/1");
    expect(safeHref(null)).toBeNull();
    expect(doiHref("10.1/x")).toBe("https://doi.org/10.1/x");
  });
  it("permission helper handles wildcards", () => {
    expect(has(null, "research:read")).toBe(false);
    expect(has(["*"], "research:read")).toBe(true);
    expect(has(["research:*"], "research:write")).toBe(true);
    expect(has(["research:read"], "research:write")).toBe(false);
  });
  it("formats helpers", () => {
    expect(splitTags("a, b,a,,")).toEqual(["a", "b"]);
    expect(authorsLine([])).toBe("No authors recorded");
    expect(authorsLine(["a", "b", "c", "d", "e"])).toBe("a, b, c, d and 1 more");
    expect(qs({ a: 1, b: "", c: null })).toBe("?a=1");
    expect(toErrorInfo(new Error("x")).message).toBe("x");
  });
});
