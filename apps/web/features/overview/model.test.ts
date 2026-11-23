import { describe, expect, it } from "vitest";
import { formatUptime, groupModules, orderedStatusCounts } from "./model";
import type { ModuleStatusOut } from "@/lib/api/types";

const mod = (name: string, maturity: ModuleStatusOut["maturity"]): ModuleStatusOut => ({ name, label: name, phase: 1, maturity, status: "active", detail: "" });

describe("overview model", () => {
  it("groups modules by maturity, omitting empty groups", () => {
    const g = groupModules([mod("a", "planned"), mod("b", "implemented"), mod("c", "planned")]);
    expect(g.map((x) => x.maturity)).toEqual(["implemented", "planned"]);
    expect(g[1]!.items).toHaveLength(2);
  });
  it("formats uptime", () => {
    expect(formatUptime(59)).toBe("0m");
    expect(formatUptime(3700)).toBe("1h 1m");
    expect(formatUptime(90000)).toBe("1d 1h");
    expect(formatUptime(NaN)).toBe("—");
  });
  it("keeps unknown task statuses", () => {
    expect(orderedStatusCounts({ weird: 2, running: 1, queued: 3 })).toEqual([["queued", 3], ["running", 1], ["weird", 2]]);
  });
});
