import { describe, expect, it } from "vitest";
import { badgeText, channelFor, kindLabel, mergeById, safeInternalLink, severityTone } from "./logic";

describe("notification logic", () => {
  it("badgeText", () => {
    expect(badgeText(0)).toBeNull();
    expect(badgeText(null)).toBeNull();
    expect(badgeText(7)).toBe("7");
    expect(badgeText(100)).toBe("99+");
  });
  it("safeInternalLink refuses external and tricky links", () => {
    expect(safeInternalLink("/task-history")).toBe("/task-history");
    expect(safeInternalLink("https://evil.example")).toBeNull();
    expect(safeInternalLink("//evil.example")).toBeNull();
    expect(safeInternalLink("/\\evil.example")).toBeNull();
    expect(safeInternalLink("javascript:alert(1)")).toBeNull();
    expect(safeInternalLink(null)).toBeNull();
  });
  it("mergeById replaces and appends", () => {
    const m = mergeById([{ id: "a", v: 1 }, { id: "b", v: 1 }], [{ id: "b", v: 2 }, { id: "c", v: 1 }]);
    expect(m).toEqual([{ id: "a", v: 1 }, { id: "b", v: 2 }, { id: "c", v: 1 }]);
  });
  it("labels, tones, defaults", () => {
    expect(kindLabel("task_failed")).toBe("Task failed");
    expect(kindLabel("future_kind")).toBe("future kind");
    expect(severityTone("critical")).toBe("danger");
    expect(channelFor({}, "system")).toEqual({ in_app: true, webhook: false });
  });
});
