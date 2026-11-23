import { readFileSync, readdirSync, statSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";
import { APP_ROUTES } from "./routes";
import { parseColor, ratio, readTokens } from "./contrast";

const WEB = join(import.meta.dirname, "..", "..");
const css = readFileSync(join(WEB, "app/globals.css"), "utf8");
const T = readTokens(css);
const BG: Record<string, string> = { bg: T.bg, "bg-2": T["bg-2"], surface: T.surface };
const c = (n: string, over = parseColor(T.bg)) => parseColor(T[n], over);

// Text tokens that must reach WCAG AA 4.5:1 on every dark surface.
const TEXT = ["text", "muted", "accent", "accent-2", "accent-3", "warm", "danger", "ok"];

describe("design token contrast (WCAG 2.2 AA)", () => {
  it("parses the expected tokens", () => {
    for (const n of [...TEXT, ...Object.keys(BG)]) expect(T[n], `missing --color-${n}`).toBeTruthy();
  });
  for (const t of TEXT)
    for (const [bn, bv] of Object.entries(BG))
      it(`${t} on ${bn} >= 4.5:1`, () => {
        expect(ratio(c(t), parseColor(bv))).toBeGreaterThanOrEqual(4.5);
      });
  it("focus ring (accent) >= 3:1 on every surface (WCAG 1.4.11)", () => {
    for (const bv of Object.values(BG)) expect(ratio(c("accent"), parseColor(bv))).toBeGreaterThanOrEqual(3);
  });
  it("accent text on accent-tinted selection stays readable (text over selection >= 4.5:1)", () => {
    const sel = parseColor("rgb(84 200 255 / 0.3)", parseColor(T.bg));
    expect(ratio(c("text"), sel)).toBeGreaterThanOrEqual(4.5);
  });
});

describe("reduced motion (static)", () => {
  it("globals.css disables animation/transition under prefers-reduced-motion", () => {
    const m = /@media \(prefers-reduced-motion: reduce\)\s*\{([\s\S]*?)\n\}/.exec(css)?.[1] ?? "";
    expect(m).toMatch(/animation-duration:\s*0\.001ms\s*!important/);
    expect(m).toMatch(/transition-duration:\s*0\.001ms\s*!important/);
    expect(m).toMatch(/scroll-behavior:\s*auto/);
  });
  it("has a visible :focus-visible style", () => {
    expect(css).toMatch(/:focus-visible\s*\{[^}]*outline:\s*2px/);
  });
});

describe("route coverage", () => {
  it("every nav route has a page.tsx", () => {
    for (const r of APP_ROUTES) {
      const p = join(WEB, "app/(app)", r, "page.tsx");
      expect(() => statSync(p), `missing ${p}`).not.toThrow();
    }
  });
  it("no unlisted app route exists (keep audit list in sync)", () => {
    const dirs = readdirSync(join(WEB, "app/(app)")).filter((d) => statSync(join(WEB, "app/(app)", d)).isDirectory());
    expect(dirs.map((d) => `/${d}`).sort()).toEqual([...APP_ROUTES].sort());
  });
});
