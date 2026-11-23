import { describe, expect, it } from "vitest";
import { buildOp, clbitsNeeded, fitOps, parseHamiltonian, toBars, validateCircuit } from "./logic";

describe("quantum logic", () => {
  it("builds ops per gate kind", () => {
    expect(buildOp("H", 0, 1, 0, 0)).toEqual({ gate: "H", targets: [0], params: [] });
    expect(buildOp("RX", 1, 0, 1.5, 0)).toEqual({ gate: "RX", targets: [1], params: [1.5] });
    expect(buildOp("CNOT", 0, 1, 0, 0)).toEqual({ gate: "CNOT", targets: [0, 1], params: [] });
    expect(buildOp("CNOT", 1, 1, 0, 0)).toBe("Control and target must be different qubits.");
    expect(buildOp("RZ", 0, 0, NaN, 0)).toMatch(/Angle/);
    expect(buildOp("MEASURE", 0, 0, 0, 2)).toEqual({ gate: "MEASURE", targets: [0], params: [], clbit: 2 });
  });
  it("validates circuits", () => {
    expect(validateCircuit({ num_qubits: 2, num_clbits: 0, ops: [] }, 16)).toContain("Add at least one gate.");
    expect(validateCircuit({ num_qubits: 17, num_clbits: 0, ops: [{ gate: "H", targets: [0], params: [] }] }, 16)[0]).toMatch(/1 to 16/);
    expect(validateCircuit({ num_qubits: 1, num_clbits: 0, ops: [{ gate: "X", targets: [3], params: [] }] }, 16)[0]).toMatch(/out of range/);
    expect(validateCircuit({ num_qubits: 1, num_clbits: 0, ops: [{ gate: "MEASURE", targets: [0], params: [], clbit: 0 }] }, 16)[0]).toMatch(/classical/);
    expect(validateCircuit({ num_qubits: 1, num_clbits: 1, ops: [{ gate: "MEASURE", targets: [0], params: [], clbit: 0 }] }, 16)).toEqual([]);
  });
  it("fits ops and counts clbits", () => {
    const ops = [{ gate: "H", targets: [2], params: [] }, { gate: "MEASURE", targets: [0], params: [], clbit: 1 }];
    expect(fitOps(ops, 2)).toHaveLength(1);
    expect(clbitsNeeded(ops)).toBe(2);
  });
  it("sorts bars and normalises", () => {
    expect(toBars({ "00": 1, "11": 3 }, 4)).toEqual([{ key: "11", value: 0.75 }, { key: "00", value: 0.25 }]);
    expect(toBars(null)).toEqual([]);
  });
  it("parses hamiltonians", () => {
    expect(parseHamiltonian("1.0 ZZ, -0.5 xi", 2)).toEqual({ terms: [{ coeff: 1, paulis: "ZZ" }, { coeff: -0.5, paulis: "XI" }] });
    expect(parseHamiltonian("1 Z", 2)).toHaveProperty("error");
    expect(parseHamiltonian("", 2)).toHaveProperty("error");
    expect(parseHamiltonian("abc", 2)).toHaveProperty("error");
  });
});
