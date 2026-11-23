"use client";
import { useState } from "react";
import { Button } from "@/components/ui/Button";
import { Input } from "@/components/ui/Input";
import { Table, TBody, Td, Th, THead, Tr } from "@/components/ui/Table";
import { buildOp, FALLBACK_GATES, isRotation, isTwo, opLabel } from "./logic";
import { Select } from "./shared";
import type { Circuit } from "./types";

const opt = (n: number) => Array.from({ length: n }, (_, i) => [String(i), `q${i}`] as const);

export function CircuitBuilder({ circuit, onChange, gates, maxQubits, disabled }: { circuit: Circuit; onChange: (c: Circuit) => void; gates?: string[]; maxQubits: number; disabled?: boolean }) {
  const list = gates && gates.length ? gates : FALLBACK_GATES;
  const [gate, setGate] = useState("H");
  const [q0, setQ0] = useState("0");
  const [q1, setQ1] = useState("1");
  const [angle, setAngle] = useState("1.5708");
  const [clbit, setClbit] = useState("0");
  const [err, setErr] = useState<string | null>(null);
  const n = circuit.num_qubits;
  const two = isTwo(gate);
  const meas = gate === "MEASURE";

  function setQubits(v: string) {
    const k = Math.min(maxQubits, Math.max(1, Math.trunc(Number(v)) || 1));
    onChange({ ...circuit, num_qubits: k, ops: circuit.ops.filter((o) => o.targets.every((t) => t < k)) });
    if (Number(q0) >= k) setQ0("0");
    if (Number(q1) >= k) setQ1(String(Math.min(1, k - 1)));
  }
  function add() {
    const op = buildOp(gate, Number(q0), Number(q1), angle.trim() === "" ? NaN : Number(angle), Number(clbit));
    if (typeof op === "string") return setErr(op);
    setErr(null);
    const need = op.clbit != null ? Math.max(circuit.num_clbits, op.clbit + 1) : circuit.num_clbits;
    onChange({ ...circuit, num_clbits: need, ops: [...circuit.ops, op] });
  }
  const remove = (i: number) => onChange({ ...circuit, ops: circuit.ops.filter((_, j) => j !== i) });
  function move(i: number, d: -1 | 1) {
    const ops = circuit.ops.slice();
    const j = i + d;
    if (j < 0 || j >= ops.length) return;
    [ops[i], ops[j]] = [ops[j]!, ops[i]!];
    onChange({ ...circuit, ops });
  }

  return (
    <div className="space-y-4">
      <div className="grid gap-3 sm:grid-cols-[8rem_1fr]">
        <label className="flex flex-col gap-1 text-xs font-medium text-muted">
          Qubits (1 to {maxQubits})
          <Input type="number" min={1} max={maxQubits} value={n} disabled={disabled} onChange={(e) => setQubits(e.target.value)} />
        </label>
      </div>

      <form onSubmit={(e) => { e.preventDefault(); add(); }} className="grid grid-cols-2 items-end gap-3 rounded-lg border border-line p-3 sm:grid-cols-3 lg:grid-cols-6" aria-label="Add gate">
        <Select label="Gate" value={gate} onChange={setGate} options={list.map((g) => [g, g] as const)} disabled={disabled} />
        <Select label={two ? "Control" : "Qubit"} value={q0} onChange={setQ0} options={opt(n)} disabled={disabled} />
        {two && <Select label="Target" value={q1} onChange={setQ1} options={opt(n)} disabled={disabled} />}
        {isRotation(gate) && (
          <label className="flex flex-col gap-1 text-xs font-medium text-muted">Angle (radians)
            <Input inputMode="decimal" value={angle} disabled={disabled} onChange={(e) => setAngle(e.target.value)} />
          </label>
        )}
        {meas && (
          <label className="flex flex-col gap-1 text-xs font-medium text-muted">Classical bit
            <Input type="number" min={0} max={maxQubits - 1} value={clbit} disabled={disabled} onChange={(e) => setClbit(e.target.value)} />
          </label>
        )}
        <Button type="submit" variant="primary" disabled={disabled}>Add gate</Button>
      </form>
      {err && <p role="alert" className="text-sm text-danger">{err}</p>}

      <section aria-label="Circuit diagram">
        <h3 className="mb-2 text-xs font-medium text-muted">Circuit ({circuit.ops.length} steps, applied left to right)</h3>
        {circuit.ops.length === 0 ? (
          <p className="rounded-lg border border-dashed border-line-strong px-4 py-6 text-center text-sm text-muted">The circuit is empty. Add a gate above or load a preset.</p>
        ) : (
          <Table caption="Circuit: one row per qubit, one column per step">
            <THead>
              <Tr><Th>Qubit</Th>{circuit.ops.map((_, i) => <Th key={i} className="text-center">{i + 1}</Th>)}</Tr>
            </THead>
            <TBody>
              {Array.from({ length: n }, (_, q) => (
                <Tr key={q}>
                  <Th scope="row" className="font-mono normal-case">q{q}</Th>
                  {circuit.ops.map((o, i) => {
                    const idx = o.targets.indexOf(q);
                    const role = o.targets.length === 2 && idx === 0 ? "control" : "";
                    return (
                      <Td key={i} className="px-2 py-2 text-center">
                        {idx < 0 ? <span aria-hidden="true" className="text-muted/50">&mdash;</span> : (
                          <span className="inline-block rounded border border-accent/40 bg-accent/10 px-1.5 py-0.5 font-mono text-xs text-accent">{role ? `${o.gate} ctrl` : o.targets.length === 2 ? `${o.gate} tgt` : opLabel(o)}</span>
                        )}
                      </Td>
                    );
                  })}
                </Tr>
              ))}
            </TBody>
          </Table>
        )}
        {circuit.ops.length > 0 && (
          <ol className="mt-3 space-y-1" aria-label="Steps">
            {circuit.ops.map((o, i) => (
              <li key={i} className="flex items-center gap-2 rounded-md border border-line px-2.5 py-1.5 text-sm">
                <span className="w-6 text-xs tabular-nums text-muted">{i + 1}</span>
                <span className="min-w-0 flex-1 truncate font-mono text-xs">{opLabel(o)} on {o.targets.map((t) => `q${t}`).join(", ")}</span>
                <Button size="sm" variant="ghost" disabled={disabled || i === 0} onClick={() => move(i, -1)} aria-label={`Move step ${i + 1} earlier`}>Up</Button>
                <Button size="sm" variant="ghost" disabled={disabled || i === circuit.ops.length - 1} onClick={() => move(i, 1)} aria-label={`Move step ${i + 1} later`}>Down</Button>
                <Button size="sm" variant="ghost" disabled={disabled} onClick={() => remove(i)} aria-label={`Remove step ${i + 1}`}>Remove</Button>
              </li>
            ))}
          </ol>
        )}
      </section>
    </div>
  );
}
