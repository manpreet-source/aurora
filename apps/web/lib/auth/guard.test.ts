import { describe, expect, it } from "vitest";
import { decide, safeNext } from "./guard";

describe("safeNext", () => {
  it("accepts relative paths", () => expect(safeNext("/chat?x=1")).toBe("/chat?x=1"));
  it("rejects external and protocol-relative targets", () => {
    expect(safeNext("https://evil.test")).toBe("/overview");
    expect(safeNext("//evil.test")).toBe("/overview");
    expect(safeNext("/\\evil")).toBe("/overview");
    expect(safeNext(null)).toBe("/overview");
  });
  it("never loops back to auth pages", () => expect(safeNext("/login")).toBe("/overview"));
});

describe("decide", () => {
  const base = { search: "", reason: null };
  it("does not redirect protected pages without an access cookie (refresh cookie is invisible to the proxy)", () =>
    expect(decide({ ...base, pathname: "/chat", search: "?a=1", hasSessionCookie: false })).toEqual({ action: "next" }));
  it("lets authenticated users through", () =>
    expect(decide({ ...base, pathname: "/chat", hasSessionCookie: true })).toEqual({ action: "next" }));
  it("never redirects on a cookie hint alone (stale cookies must not loop)", () => {
    expect(decide({ ...base, pathname: "/login", hasSessionCookie: true })).toEqual({ action: "next" });
    expect(decide({ ...base, pathname: "/login", hasSessionCookie: true, reason: "session_expired" })).toEqual({ action: "next" });
  });
  it("allows anonymous users on auth pages", () =>
    expect(decide({ ...base, pathname: "/register", hasSessionCookie: false })).toEqual({ action: "next" }));
});
