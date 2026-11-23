import { describe, expect, it } from "vitest";
import { deriveCore, nodePosition, type OverviewStateLike } from "./derive";

const base: OverviewStateLike = { generated_at: "2026-01-01T00:00:00Z", system: { status: "ok", version: "0" } };

describe("deriveCore", () => {
  it("is idle and honest with no sections", () => {
    const m = deriveCore(base);
    expect(m.working).toBe(false);
    expect(m.headline).toBe("Idle: nothing running");
    expect(m.nodes).toHaveLength(13);
    expect(m.nodes.every((x) => x.state === "unavailable")).toBe(true);
  });
  it("works only when tasks are running", () => {
    const m = deriveCore({ ...base, tasks: { counts_by_status: { running: 2 }, running: 2 } });
    expect(m.working).toBe(true);
    expect(m.nodes[0].state).toBe("active");
  });
  it("flags simulated-only models and invalid audit chain", () => {
    const m = deriveCore({
      ...base,
      models: { providers_total: 1, providers_healthy: 1, models_enabled: 1, circuits_open: 0, simulated_only: true },
      audit: { chain_valid: false, events_total: 3 },
    });
    expect(m.nodes.find((x) => x.id === "models")?.state).toBe("attention");
    expect(m.nodes.find((x) => x.id === "audit")?.state).toBe("attention");
  });
  it("marks absent optional sections as not loaded, never as zero", () => {
    const m = deriveCore(base);
    for (const id of ["agents", "research", "learning", "simulation"]) {
      const node = m.nodes.find((x) => x.id === id)!;
      expect(node.state).toBe("unavailable");
      expect(node.metric).toBe("not loaded");
    }
  });
  it("derives agents, research, learning, simulation and memory graph from reported data only", () => {
    const m = deriveCore({
      ...base,
      memory: { records: 4, unverified: 1, quarantined: 0, embedding_model: "local-hash-v1", neural_embeddings: false },
      knowledge_graph: { entities: 7, relationships: 9 },
      agents: { defined: 3, enabled: 2, runs_24h: 5, running: 1, failed_24h: 0 },
      research: { projects: 0, papers: 0, hypotheses: 0, aurora_generated_hypotheses: 0, reports: 0, sources_live_verified: 0 },
      learning: { jobs: 2, active_jobs: 0, runs_24h: 1, failed_24h: 1, records_rejected_24h: 3 },
      simulation: { scenarios: 2, runs_24h: 0, mode: "simulation" },
    });
    const get = (id: string) => m.nodes.find((x) => x.id === id)!;
    expect(m.working).toBe(true);
    expect(get("agents").state).toBe("active");
    expect(get("research").state).toBe("idle");
    expect(get("learning").state).toBe("attention");
    expect(get("simulation").state).toBe("ok");
    expect(get("simulation").details.join(" ")).toMatch(/not real-world/);
    expect(get("memory").details.join(" ")).toMatch(/7 entities, 9 relationships/);
    expect(get("memory").details.join(" ")).toMatch(/not neural/);
  });
  it("positions first node at top", () => {
    expect(nodePosition(0, 4, 100, 100, 50)).toEqual({ x: 100, y: 50 });
  });
});
