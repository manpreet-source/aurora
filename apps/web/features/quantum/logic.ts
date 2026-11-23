import type { Circuit, GateOp } from "./types";

export const ROTATION = ["RX", "RY", "RZ"] as const;
export const TWO_QUBIT = ["CNOT", "CZ", "SWAP"] as const;
export const SINGLE = ["H", "X", "Y", "Z", "S", "T", "SDG", "TDG"] as const;
export const FALLBACK_GATES = [...SINGLE, ...ROTATION, ...TWO_QUBIT, "MEASURE"];

export const isRotation = (g: string) => (ROTATION as readonly string[]).includes(g);
export const isTwo = (g: string) => (TWO_QUBIT as readonly string[]).includes(g);

/** Client-side mirror of the server validation so errors show before submit. The server stays authoritative. */
export function validateCircuit(c: Circuit, maxQubits: number): string[] {
  const errs: string[] = [];
  if (!Number.isInteger(c.num_qubits) || c.num_qubits < 1 || c.num_qubits > maxQubits) errs.push(`Qubits must be 1 to ${maxQubits}.`);
  if (c.ops.length === 0) errs.push("Add at least one gate.");
  c.ops.forEach((op, i) => {
    const n = i + 1;
    if (op.targets.some((t) => t < 0 || t >= c.num_qubits)) errs.push(`Step ${n} (${op.gate}): qubit index out of range.`);
    if (new Set(op.targets).size !== op.targets.length) errs.push(`Step ${n} (${op.gate}): targets must differ.`);
    if (op.gate === "MEASURE" && (op.clbit == null || op.clbit < 0 || op.clbit >= c.num_clbits)) errs.push(`Step ${n}: MEASURE needs a valid classical bit.`);
  });
  return errs;
}

/** Build an op from form input. Returns an error string when the input cannot form a valid gate. */
export function buildOp(gate: string, q0: number, q1: number, angle: number, clbit: number): GateOp | string {
  if (isTwo(gate)) {
    if (q0 === q1) return "Control and target must be different qubits.";
    return { gate, targets: [q0, q1], params: [] };
  }
  if (isRotation(gate)) {
    if (!Number.isFinite(angle)) return "Angle must be a number (radians).";
    return { gate, targets: [q0], params: [angle] };
  }
  if (gate === "MEASURE") return { gate, targets: [q0], params: [], clbit };
  return { gate, targets: [q0], params: [] };
}

/** Number of classical bits needed so every MEASURE has a slot. */
export const clbitsNeeded = (ops: GateOp[]) => ops.reduce((m, o) => (o.clbit != null ? Math.max(m, o.clbit + 1) : m), 0);

/** Drop ops that no longer fit after the qubit count shrinks. */
export const fitOps = (ops: GateOp[], n: number) => ops.filter((o) => o.targets.every((t) => t < n));

export const opLabel = (o: GateOp) =>
  o.gate + (o.params.length ? `(${+o.params[0]!.toFixed(4)})` : "") + (o.clbit != null ? ` -> c${o.clbit}` : "");

export const PRESETS: Record<string, { label: string; circuit: Circuit }> = {
  bell: {
    label: "Bell pair",
    circuit: { num_qubits: 2, num_clbits: 0, ops: [{ gate: "H", targets: [0], params: [] }, { gate: "CNOT", targets: [0, 1], params: [] }] },
  },
  ghz3: {
    label: "GHZ (3 qubits)",
    circuit: { num_qubits: 3, num_clbits: 0, ops: [{ gate: "H", targets: [0], params: [] }, { gate: "CNOT", targets: [0, 1], params: [] }, { gate: "CNOT", targets: [1, 2], params: [] }] },
  },
  plus: {
    label: "Uniform superposition (2 qubits)",
    circuit: { num_qubits: 2, num_clbits: 0, ops: [{ gate: "H", targets: [0], params: [] }, { gate: "H", targets: [1], params: [] }] },
  },
};

export interface Bar { key: string; value: number }
/** Sorted bars (descending value, then key). `total` normalises counts to fractions when given. */
export function toBars(data: Record<string, number> | null | undefined, total?: number): Bar[] {
  if (!data) return [];
  return Object.entries(data)
    .map(([key, v]) => ({ key, value: total ? v / total : v }))
    .sort((a, b) => b.value - a.value || a.key.localeCompare(b.key));
}

/** Parse "1.0 ZZ, -0.5 XI" style input. */
export function parseHamiltonian(text: string, n: number): { terms: { coeff: number; paulis: string }[] } | { error: string } {
  const parts = text.split(/[\n,;]+/).map((s) => s.trim()).filter(Boolean);
  if (parts.length === 0) return { error: "Enter at least one term, for example 1.0 ZZ." };
  const terms: { coeff: number; paulis: string }[] = [];
  for (const p of parts) {
    const m = /^([+-]?\d*\.?\d+(?:[eE][+-]?\d+)?)\s+([IXYZixyz]+)$/.exec(p);
    if (!m) return { error: `Cannot read term "${p}". Use "<coefficient> <Paulis>", e.g. -0.5 XI.` };
    const paulis = m[2]!.toUpperCase();
    if (paulis.length !== n) return { error: `Term "${p}" must have exactly ${n} Pauli letters.` };
    terms.push({ coeff: Number(m[1]), paulis });
  }
  return { terms };
}

export const pct = (x: number) => `${(x * 100).toFixed(x > 0 && x < 0.001 ? 3 : 1)}%`;
export const amp = ([re, im]: [number, number]) => `${re.toFixed(4)} ${im < 0 ? "-" : "+"} ${Math.abs(im).toFixed(4)}i`;
