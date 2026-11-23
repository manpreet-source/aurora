import { afterEach, describe, expect, it, vi } from "vitest";
import { ApiError } from "@/lib/api/errors";
import { apiClient } from "@/lib/api/client";
import { can, selfApi, toErr } from "./api";

afterEach(() => vi.restoreAllMocks());

describe("self-improvement api helpers", () => {
  it("can() honours wildcard and exact permissions", () => {
    expect(can(["*"], "evolution:approve")).toBe(true);
    expect(can(["evolution:read"], "evolution:approve")).toBe(false);
    expect(can(undefined, "x")).toBe(false);
  });

  it("toErr extracts the approval id from approval_required", () => {
    const e = new ApiError({ status: 409, code: "approval_required", message: "x", details: { approval_id: "ap-1" }, requestId: "r1" });
    const i = toErr(e);
    expect(i.approvalId).toBe("ap-1");
    expect(i.requestId).toBe("r1");
    expect(toErr(new ApiError({ status: 403, code: "forbidden", message: "no" })).approvalId).toBeNull();
  });

  it("calls the contract routes with the right method, path and body", async () => {
    const post = vi.spyOn(apiClient, "post").mockResolvedValue({} as never);
    const get = vi.spyOn(apiClient, "get").mockResolvedValue({ items: [], next_cursor: null } as never);
    await selfApi.approve("p 1", { approval_id: "a" });
    expect(post).toHaveBeenCalledWith("/evolution/proposals/p%201/approve", { approval_id: "a" });
    await selfApi.rollbackRelease("r1", { reason: "bad" });
    expect(post).toHaveBeenCalledWith("/evolution/releases/r1/rollback", { reason: "bad" });
    await selfApi.rollbackModel("m1", { stage: "active", approval_id: "a" });
    expect(post).toHaveBeenCalledWith("/training/models/m1/rollback", { stage: "active", approval_id: "a" });
    await selfApi.proposals({ stage: "proposal" });
    expect(get).toHaveBeenCalledWith("/evolution/proposals", { limit: 25, stage: "proposal" }, undefined);
  });
});
