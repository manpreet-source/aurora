"use client";

import { Badge } from "@/components/ui/Badge";
import type { Section } from "./useShellData";
import type { ShellModels } from "./shell-api";

/** Provider state from GET /overview/state. Unknown stays unknown. */
export function ModelBadge({ models }: { models: Section<ShellModels | null> }) {
  if (!models.loaded) return <Badge>Models: checking…</Badge>;
  const m = models.data;
  if (models.error || !m) return <Badge tone="neutral" title={models.error?.message}>Models: unavailable</Badge>;
  if (m.providers_total === 0) return <Badge tone="warm">No model provider configured</Badge>;
  if (m.simulated_only) {
    return (
      <Badge tone="warm" title="Only the deterministic local fallback is usable. Replies are labelled simulated.">
        Local fallback only (not an LLM)
      </Badge>
    );
  }
  const ok = m.providers_healthy > 0;
  return (
    <Badge tone={ok ? "ok" : "danger"}>
      Providers {m.providers_healthy}/{m.providers_total} healthy
    </Badge>
  );
}
