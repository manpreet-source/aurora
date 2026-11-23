import { Badge } from "@/components/ui/Badge";

/** Marks output produced by the deterministic local fallback or a simulation. Never hide this. */
export function SimulatedBadge({ label = "simulated" }: { label?: string }) {
  return (
    <Badge tone="warm" title="Produced by the deterministic local fallback or a simulation, not a language model.">
      {label}
    </Badge>
  );
}
