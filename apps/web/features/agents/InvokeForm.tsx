"use client";
import { useState } from "react";
import { SimulatedBadge } from "@/components/shell/SimulatedBadge";
import { Button } from "@/components/ui/Button";
import { Field, Textarea } from "@/components/ui/Input";
import { useToast } from "@/components/ui/Toast";
import { agentsApi, toErr } from "./api";
import { Dl, StatusBadge } from "./shared";
import type { AgentOut, InvokeOut } from "./types";

/** Single bounded run of one agent via the roster invoke route. */
export function InvokeForm({ agent }: { agent: Pick<AgentOut, "key" | "name" | "status" | "builtin"> }) {
  const { toast } = useToast();
  const [input, setInput] = useState("");
  const [busy, setBusy] = useState(false);
  const [out, setOut] = useState<InvokeOut | null>(null);
  const disabled = agent.status !== "enabled";

  async function run() {
    setBusy(true);
    setOut(null);
    try { setOut(await agentsApi.invoke(agent.key, { input })); } catch (e) { toast(toErr(e).message, "error"); } finally { setBusy(false); }
  }
  const summary = out && typeof out.output.summary === "string" ? out.output.summary : null;
  const conf = out && typeof out.output.confidence === "number" ? out.output.confidence : null;
  return (
    <div className="space-y-3">
      {disabled && <p className="text-sm text-warm">This agent is {agent.status}; enable it before assigning a task.</p>}
      <form onSubmit={(e) => { e.preventDefault(); void run(); }} className="space-y-3">
        <Field label={`Task for ${agent.name}`} hint="A single bounded run. Limits, scopes and policy are enforced by the server.">{(p) => <Textarea {...p} value={input} maxLength={16000} onChange={(e) => setInput(e.target.value)} />}</Field>
        <Button type="submit" variant="primary" loading={busy} disabled={disabled || !input.trim()}>Run agent</Button>
      </form>
      {out && (
        <div role="status" className="space-y-2 rounded-lg border border-line p-3">
          <p className="flex flex-wrap items-center gap-2 text-sm"><StatusBadge s={out.status} />{out.simulated && <SimulatedBadge />}{out.provider_label && <span className="text-xs text-muted">{out.provider_label}</span>}</p>
          {out.error && <p className="text-sm text-danger">{out.error}</p>}
          {summary && <p className="whitespace-pre-wrap text-sm">{summary}</p>}
          <Dl rows={[["Confidence", conf == null ? "not derivable" : conf.toFixed(2)], ["Tool calls", out.tool_calls], ["Run", <span key="r" className="font-mono text-xs break-all">{out.run_id}</span>]]} />
          <details><summary className="cursor-pointer text-xs text-muted">Raw output</summary><pre className="mt-1 max-h-60 overflow-auto rounded bg-white/4 p-2 text-xs">{JSON.stringify(out.output, null, 2)}</pre></details>
        </div>
      )}
    </div>
  );
}
