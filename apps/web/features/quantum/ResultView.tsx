"use client";
import { Badge } from "@/components/ui/Badge";
import { Table, TBody, Td, Th, THead, Tr } from "@/components/ui/Table";
import { amp } from "./logic";
import { Histogram } from "./shared";
import type { QuantumResult } from "./types";

export function ResultView({ result }: { result: QuantumResult }) {
  const n = result.num_qubits;
  const sv = result.statevector ?? null;
  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center gap-2 text-xs text-muted">
        <Badge tone="accent">{result.mode}{result.simulated ? " (simulated)" : ""}</Badge>
        <span>backend <span className="font-mono text-text">{result.backend}</span></span>
        <span>{n} qubits</span>
        <span>{result.shots === 0 ? "analytic (no sampling)" : `${result.shots} shots`}</span>
        <span>seed {result.seed}</span>
      </div>
      <div className="grid gap-6 lg:grid-cols-2">
        <Histogram title="Exact probabilities (nonzero outcomes; qubit 0 is the rightmost bit)" data={result.probabilities} unit="fraction" />
        {result.counts
          ? <Histogram title={`Sampled counts, as fractions of ${result.shots} shots`} data={result.counts} total={result.shots} unit="fraction" />
          : <p className="text-sm text-muted">No sampling was requested (0 shots), so there are no counts.</p>}
      </div>
      {result.measured_clbits && Object.keys(result.measured_clbits).length > 0 && (
        <p className="text-sm text-muted">Mid-circuit measured classical bits: <span className="font-mono text-text">{Object.entries(result.measured_clbits).map(([k, v]) => `c${k}=${v}`).join("  ")}</span></p>
      )}
      {sv && (
        <details className="rounded-lg border border-line">
          <summary className="cursor-pointer px-3 py-2 text-sm">Statevector ({sv.length} amplitudes)</summary>
          <div className="max-h-80 overflow-y-auto p-3">
            <Table caption="Statevector amplitudes">
              <THead><Tr><Th>Basis state</Th><Th>Amplitude</Th><Th className="text-right">Probability</Th></Tr></THead>
              <TBody>
                {sv.slice(0, 128).map((a, i) => (
                  <Tr key={i}>
                    <Td className="font-mono">|{i.toString(2).padStart(n, "0")}&gt;</Td>
                    <Td className="font-mono tabular-nums">{amp(a)}</Td>
                    <Td className="text-right tabular-nums">{(a[0] * a[0] + a[1] * a[1]).toFixed(5)}</Td>
                  </Tr>
                ))}
              </TBody>
            </Table>
            {sv.length > 128 && <p className="mt-2 text-xs text-muted">Showing the first 128 of {sv.length} amplitudes.</p>}
          </div>
        </details>
      )}
    </div>
  );
}
