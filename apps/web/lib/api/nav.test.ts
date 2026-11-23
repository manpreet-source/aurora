import { execFileSync } from "node:child_process";
import { resolve } from "node:path";
import { describe, expect, it } from "vitest";
import { NAV_ITEMS } from "@/components/shell/nav";
import { can } from "./permissions";

describe("nav mirrors backend NAV_PAGES", () => {
  it("has the same slugs and labels in the same order", () => {
    const root = resolve(__dirname, "../../../..");
    const py = resolve(root, ".venv/bin/python");
    const out = execFileSync(
      py,
      ["-c", "import json;from aurora.contracts.nav import NAV_PAGES as N;print(json.dumps([[p.slug,p.label] for p in N]))"],
      { cwd: resolve(root, "backend"), env: { ...process.env, PYTHONPATH: resolve(root, "backend") } },
    ).toString();
    expect(NAV_ITEMS.map((n) => [n.slug, n.label])).toEqual(JSON.parse(out));
  });
});

describe("can()", () => {
  it("honours the owner wildcard and exact names", () => {
    expect(can(["*"], "security:stop")).toBe(true);
    expect(can(["a:b"], "a:b")).toBe(true);
    expect(can(["a:b"], "c:d")).toBe(false);
    expect(can(undefined, "a:b")).toBe(false);
  });
});
