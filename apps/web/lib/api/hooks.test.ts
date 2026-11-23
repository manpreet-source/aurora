import { describe, expect, it } from "vitest";
import * as hooks from "./hooks";

describe("generated hooks", () => {
  it("export one hook per GET route group entry and the approval helper", () => {
    const names = Object.keys(hooks).filter((k) => k.startsWith("use"));
    for (const n of ["useAgentRegistryList", "useAgentMessagesListMessages", "useAgentRegistryListTemplates", "useApprovalAction", "useMutation", "useOverview"]) {
      expect(names, n).toContain(n);
    }
    expect(names.length).toBeGreaterThan(150);
    for (const n of names) expect(typeof (hooks as Record<string, unknown>)[n]).toBe("function");
  });
});
