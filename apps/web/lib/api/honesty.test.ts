import { describe, expect, it } from "vitest";
import { ApiError } from "./errors";
import { approvalNeeded, runWithApproval } from "./approvals";
import { BADGES, availabilityBadge, badgesFor, type BadgeKey } from "./badges";

const keys = (o: unknown) => badgesFor(o).map((b) => b.key);

describe("badgesFor", () => {
  it("derives badges only from flags that are present", () => {
    expect(keys({})).toEqual([]);
    expect(keys(null)).toEqual([]);
    expect(keys({ simulated: true })).toEqual(["simulated"]);
    expect(keys({ simulated: false, availability: "available", neural: true })).toEqual([]);
    expect(keys({ availability: "simulation", mode: "simulation" })).toEqual(["simulation"]);
    expect(keys({ availability: "unavailable" })).toEqual(["unavailable"]);
    expect(keys({ neural: false })).toEqual(["non_neural"]);
    expect(keys({ origin: "aurora_generated", verification: "experimental" })).toEqual(["experimental", "aurora_generated"]);
    expect(keys({ origin: "user" })).toEqual([]);
    expect(keys({ verification: "source_verified" })).toEqual(["verified"]);
    expect(keys({ verification: "disputed" })).toEqual([]);
    expect(keys({ requires_approval: true })).toEqual(["approval_required"]);
  });
  it("uses only the contract vocabulary", () => {
    const expected: BadgeKey[] = [
      "simulated", "simulation", "unverified", "unavailable", "not_configured", "experimental", "non_neural",
      "aurora_generated", "published", "verified", "expert_attested", "approval_required", "unexecuted", "demo_scale",
    ];
    expect(Object.keys(BADGES).sort()).toEqual([...expected].sort());
    expect(availabilityBadge("available")).toBeNull();
    expect(availabilityBadge("not_configured")?.label).toBe("Not configured");
  });
});

describe("approvals", () => {
  const needs = new ApiError({ status: 409, code: "approval_required", message: "m", details: { approval_id: "ap9" } });
  it("extracts the approval link and ignores other errors", () => {
    expect(approvalNeeded(needs)).toEqual({ approvalId: "ap9", href: "/security?approval=ap9" });
    expect(approvalNeeded(new ApiError({ status: 500, code: "internal_error", message: "x" }))).toBeNull();
    expect(approvalNeeded(new Error("x"))).toBeNull();
  });
  it("reports needs_approval, retries with the id, rethrows the rest", async () => {
    const calls: Array<string | undefined> = [];
    const run = async (id?: string) => {
      calls.push(id);
      if (!id) throw needs;
      return "ok";
    };
    const first = await runWithApproval(run);
    expect(first).toMatchObject({ status: "needs_approval", approval: { approvalId: "ap9" } });
    expect(await runWithApproval(run, "ap9")).toEqual({ status: "done", result: "ok" });
    expect(calls).toEqual([undefined, "ap9"]);
    await expect(runWithApproval(async () => { throw new Error("boom"); })).rejects.toThrow("boom");
  });
});
