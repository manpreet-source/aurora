import { Badge, type BadgeTone } from "@/components/ui/Badge";
import { ErrorState } from "@/components/ui/EmptyState";
import type { Availability, CommandStatus, ErrInfo } from "./api";

export const mono = "font-mono text-xs break-all";

const AV: Record<Availability, [BadgeTone, string]> = {
  available: ["ok", "Available"],
  simulation: ["accent", "Simulation"],
  unverified: ["warm", "Unverified"],
  not_configured: ["warm", "Not configured"],
  unavailable: ["danger", "Unavailable"],
};
export function AvailabilityBadge({ value }: { value: Availability }) {
  const [tone, label] = AV[value] ?? ["neutral", String(value)];
  return <Badge tone={tone}>{label}</Badge>;
}

const CS: Record<CommandStatus, [BadgeTone, string]> = {
  pending_approval: ["warm", "Awaiting approval"],
  rejected: ["danger", "Rejected"],
  executed: ["ok", "Executed"],
  failed: ["danger", "Failed"],
  unavailable: ["danger", "Unavailable"],
};
export function StatusBadge({ status, simulated }: { status: CommandStatus; simulated: boolean }) {
  const [tone, label] = CS[status] ?? ["neutral", String(status)];
  return <span className="inline-flex flex-wrap gap-1"><Badge tone={tone}>{status === "executed" && simulated ? "Executed in simulation" : label}</Badge></span>;
}

export function ErrBox({ error, onRetry, title }: { error: ErrInfo; onRetry?: () => void; title?: string }) {
  return <ErrorState title={title} message={error.message} requestId={error.requestId} onRetry={onRetry} />;
}

export function Select({ label, value, onChange, options, disabled }: {
  label: string; value: string; onChange: (v: string) => void; options: ReadonlyArray<readonly [string, string]>; disabled?: boolean;
}) {
  return (
    <label className="flex flex-col gap-1 text-xs font-medium text-muted">
      {label}
      <select value={value} disabled={disabled} onChange={(e) => onChange(e.target.value)} className="h-10 rounded-lg border border-line-strong bg-bg-2 px-2 text-sm font-normal text-text disabled:opacity-50">
        {options.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
      </select>
    </label>
  );
}

export function Json({ value }: { value: unknown }) {
  return (
    <pre tabIndex={0} className="max-h-60 overflow-auto rounded-lg border border-line bg-bg-2 p-3 font-mono text-xs text-text">
      {JSON.stringify(value, null, 2)}
    </pre>
  );
}
