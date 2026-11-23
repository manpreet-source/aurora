import { describe, expect, it } from "vitest";
import type { MessageOut } from "@/lib/api/types";
import { asCitations, asStrings, safeUrl, type AgentTurn } from "./agent-types";
import { buildPrintHtml } from "./pdf";

describe("agent-types helpers", () => {
  it("only allows http(s) links", () => {
    expect(safeUrl("https://arxiv.org/abs/1")).toBe("https://arxiv.org/abs/1");
    expect(safeUrl("javascript:alert(1)")).toBeNull();
    expect(safeUrl("not a url")).toBeNull();
    expect(safeUrl(null)).toBeNull();
  });
  it("drops malformed citations and non-string steps", () => {
    expect(asCitations([{ id: "E1", title: "t" }, { title: "x" }, null, 3])).toHaveLength(1);
    expect(asCitations("nope")).toEqual([]);
    expect(asStrings(["a", 2, "b"])).toEqual(["a", "b"]);
  });
});

describe("buildPrintHtml", () => {
  const msg = { id: "m1", role: "user", content: "<script>alert(1)</script>", created_at: "2026-01-01T00:00:00Z", simulated: false, model_name: null } as unknown as MessageOut;
  const turn = {
    id: "t1", agentKey: "researcher", agentName: "Researcher", input: "q", research: true, createdAt: "2026-01-01T00:00:01Z", state: "done",
    out: { agent_key: "researcher", run_id: "r1", status: "succeeded", tool_calls: 0, simulated: true, provider_label: null, error: null, output: { summary: "ans [E1]", citations: [{ id: "E1", kind: "source", title: "Paper <b>", ref: "10.1/x" }] } },
    error: null, requestId: null, approvalId: null, run: null, executions: null, timelineError: null,
  } as AgentTurn;
  it("escapes content, labels simulation, lists sources, skips pending messages", () => {
    const html = buildPrintHtml("T", [msg, { ...msg, id: "pending-user" }], [turn]);
    expect(html).not.toContain("<script>alert");
    expect(html).toContain("&lt;script&gt;");
    expect(html).toContain("(simulated output)");
    expect(html).toContain("[E1] Paper &lt;b&gt;");
    expect(html.match(/<h3>You/g)).toHaveLength(1);
  });
});
