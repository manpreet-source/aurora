/** Mirrors backend contracts quantum.py / quantum_providers.py (docs/CONTRACT.md). */
export type Availability = "available" | "simulation" | "unverified" | "not_configured" | "unavailable";
export type JobState = "queued" | "running" | "succeeded" | "failed" | "cancelled";

export interface GateOp { gate: string; targets: number[]; params: number[]; clbit?: number | null }
export interface Circuit { num_qubits: number; num_clbits: number; ops: GateOp[] }
export interface CircuitCreate { name: string; circuit: Circuit; description?: string }
export interface CircuitOut { id: string; name: string; circuit: Circuit; description: string; created_by: string; created_at: string }

export interface QuantumJobCreate { circuit_id?: string | null; circuit?: Circuit | null; shots: number; seed: number; backend: string; return_statevector: boolean }
export interface QuantumResult {
  mode: string; simulated: boolean; backend: string; num_qubits: number; shots: number; seed: number;
  probabilities: Record<string, number>; counts?: Record<string, number> | null;
  statevector?: [number, number][] | null; measured_clbits?: Record<string, number> | null;
}
export interface QuantumJobOut {
  id: string; circuit_id: string | null; state: JobState; backend: string; shots: number; seed: number;
  result: QuantumResult | null; error?: string | null; task_id?: string | null; created_by: string; created_at: string; finished_at?: string | null;
}
export interface QuantumCapabilitiesOut { mode: string; max_qubits: number; gates: string[]; backends: Record<string, Availability>; statement: string }

export interface ProviderOut { name: string; mode: string; availability: Availability; version?: string | null; detail: string }
export interface ProviderCapabilityOut { name: string; mode: string; availability: Availability; max_qubits: number | null; gates: string[]; credentials_configured: boolean; detail: string }
export interface CrossCheckOut {
  numpy_probabilities: Record<string, number>; qiskit_probabilities: Record<string, number> | null;
  max_abs_diff: number | null; agree: boolean | null; qiskit_available: boolean; detail: string;
}
export interface PauliTerm { coeff: number; paulis: string }
export interface VqeIn { num_qubits: number; hamiltonian: PauliTerm[]; layers: number; max_iter: number; seed: number }
export interface VqeOut {
  mode: string; simulated: boolean; energy: number; exact_ground_energy: number; abs_error: number;
  params: number[]; iterations: number; history: number[]; converged: boolean; extras: Record<string, unknown>;
}
