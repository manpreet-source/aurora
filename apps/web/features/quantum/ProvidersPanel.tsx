"use client";
import { useState } from "react";
import { Button } from "@/components/ui/Button";
import { Card, CardHeader } from "@/components/ui/Card";
import { EmptyState } from "@/components/ui/EmptyState";
import { Input, Textarea } from "@/components/ui/Input";
import { LoadingState } from "@/components/ui/Skeleton";
import { useToast } from "@/components/ui/Toast";
import { usePolling } from "@/lib/api/hooks/use-polling";
import { quantumApi, toErr } from "./api";
import { parseHamiltonian, PRESETS } from "./logic";
import { AvailBadge, ErrBox, Histogram } from "./shared";
import type { CrossCheckOut, ProviderCapabilityOut, ProviderOut, VqeOut } from "./types";

function ProviderCard({ p }: { p: ProviderOut }) {
  const [caps, setCaps] = useState<ProviderCapabilityOut | null>(null);
  const [err, setErr] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  async function check() {
    setBusy(true); setErr(null);
    try { setCaps(await quantumApi.providerCaps(p.name)); } catch (e) { setErr(e); } finally { setBusy(false); }
  }
  return (
    <li className="rounded-lg border border-line p-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <span className="font-mono text-sm">{p.name}</span>
        <span className="flex items-center gap-1.5"><span className="text-xs text-muted">{p.mode}</span><AvailBadge a={p.availability} /></span>
      </div>
      <p className="mt-1 text-xs text-muted">{p.detail || "No detail reported."}{p.version ? ` Version ${p.version}.` : ""}</p>
      <div className="mt-2"><Button size="sm" loading={busy} onClick={() => void check()}>Check capabilities</Button></div>
      {err != null && <div className="mt-2"><ErrBox error={err} /></div>}
      {caps && (
        <dl className="mt-3 grid grid-cols-[auto_1fr] gap-x-4 gap-y-1 text-xs">
          <dt className="text-muted">Max qubits</dt><dd>{caps.max_qubits ?? "not reported"}</dd>
          <dt className="text-muted">Credentials</dt><dd>{caps.credentials_configured ? "configured" : "not configured"}</dd>
          <dt className="text-muted">Gates</dt><dd className="font-mono">{caps.gates.length ? caps.gates.join(" ") : "none reported"}</dd>
          {caps.detail && <><dt className="text-muted">Detail</dt><dd>{caps.detail}</dd></>}
        </dl>
      )}
    </li>
  );
}

function CrossCheck() {
  const { toast } = useToast();
  const [preset, setPreset] = useState("bell");
  const [shots, setShots] = useState("4096");
  const [seed, setSeed] = useState("0");
  const [tol, setTol] = useState("0.05");
  const [busy, setBusy] = useState(false);
  const [out, setOut] = useState<CrossCheckOut | null>(null);
  async function go() {
    setBusy(true);
    try { setOut(await quantumApi.crosscheck({ circuit: PRESETS[preset]!.circuit, shots: Number(shots), seed: Number(seed), tolerance: Number(tol) })); } catch (e) { toast(toErr(e).message, "error"); } finally { setBusy(false); }
  }
  const okShots = Number.isInteger(Number(shots)) && Number(shots) >= 1 && Number(shots) <= 200_000;
  const okTol = Number(tol) > 0 && Number(tol) <= 0.5;
  return (
    <Card>
      <CardHeader title="Cross-check simulators" description="Runs a preset circuit on the numpy simulator and, if installed, qiskit-aer, and compares the probabilities." />
      <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
        <label className="flex flex-col gap-1 text-xs font-medium text-muted">Circuit
          <select value={preset} onChange={(e) => setPreset(e.target.value)} className="h-10 rounded-lg border border-line-strong bg-bg-2 px-2 text-sm font-normal text-text">
            {Object.entries(PRESETS).map(([k, p]) => <option key={k} value={k}>{p.label}</option>)}
          </select>
        </label>
        <label className="flex flex-col gap-1 text-xs font-medium text-muted">Shots<Input type="number" value={shots} onChange={(e) => setShots(e.target.value)} /></label>
        <label className="flex flex-col gap-1 text-xs font-medium text-muted">Seed<Input type="number" value={seed} onChange={(e) => setSeed(e.target.value)} /></label>
        <label className="flex flex-col gap-1 text-xs font-medium text-muted">Tolerance (0 to 0.5)<Input type="number" step="0.01" value={tol} onChange={(e) => setTol(e.target.value)} /></label>
      </div>
      <div className="mt-4"><Button variant="primary" loading={busy} disabled={!okShots || !okTol} onClick={() => void go()}>Run cross-check</Button></div>
      {out && (
        <div className="mt-5 space-y-4" aria-live="polite">
          <p className="text-sm">
            {out.agree === null ? <span className="text-warm">Could not cross-check. </span> : out.agree ? <span className="text-ok">The simulators agree. </span> : <span className="text-danger">The simulators disagree. </span>}
            {out.max_abs_diff !== null && <span className="text-muted">Max absolute difference {out.max_abs_diff.toExponential(2)}. </span>}
            <span className="text-muted">{out.detail}</span>
          </p>
          <div className="grid gap-6 lg:grid-cols-2">
            <Histogram title="numpy_statevector" data={out.numpy_probabilities} unit="fraction" />
            {out.qiskit_available && out.qiskit_probabilities
              ? <Histogram title="qiskit_aer" data={out.qiskit_probabilities} unit="fraction" />
              : <p className="text-sm text-muted">qiskit-aer is not available here, so there is nothing to compare against.</p>}
          </div>
        </div>
      )}
    </Card>
  );
}

function Vqe() {
  const { toast } = useToast();
  const [n, setN] = useState("2");
  const [ham, setHam] = useState("1.0 ZZ\n0.5 XI\n0.5 IX");
  const [layers, setLayers] = useState("2");
  const [iter, setIter] = useState("100");
  const [seed, setSeed] = useState("0");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [out, setOut] = useState<VqeOut | null>(null);
  async function go() {
    const nq = Number(n);
    const h = parseHamiltonian(ham, nq);
    if ("error" in h) return setErr(h.error);
    setErr(null); setBusy(true);
    try { setOut(await quantumApi.vqe({ num_qubits: nq, hamiltonian: h.terms, layers: Number(layers), max_iter: Number(iter), seed: Number(seed) })); } catch (e) { toast(toErr(e).message, "error"); } finally { setBusy(false); }
  }
  const bad = !(Number.isInteger(Number(n)) && Number(n) >= 1 && Number(n) <= 6) || !(Number(layers) >= 1 && Number(layers) <= 6) || !(Number(iter) >= 1 && Number(iter) <= 500);
  return (
    <Card>
      <CardHeader title="Variational demo (VQE-style)" description="A classical optimiser tunes a simulated circuit to minimise a Hamiltonian energy. Compared with an exact classical eigenvalue. Simulation only." />
      <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
        <label className="flex flex-col gap-1 text-xs font-medium text-muted">Qubits (1 to 6)<Input type="number" value={n} onChange={(e) => setN(e.target.value)} /></label>
        <label className="flex flex-col gap-1 text-xs font-medium text-muted">Layers (1 to 6)<Input type="number" value={layers} onChange={(e) => setLayers(e.target.value)} /></label>
        <label className="flex flex-col gap-1 text-xs font-medium text-muted">Max iterations (1 to 500)<Input type="number" value={iter} onChange={(e) => setIter(e.target.value)} /></label>
        <label className="flex flex-col gap-1 text-xs font-medium text-muted">Seed<Input type="number" value={seed} onChange={(e) => setSeed(e.target.value)} /></label>
      </div>
      <label className="mt-3 flex flex-col gap-1 text-xs font-medium text-muted">Hamiltonian terms (one per line: coefficient then Pauli string)
        <Textarea className="font-mono" value={ham} onChange={(e) => setHam(e.target.value)} />
      </label>
      {err && <p role="alert" className="mt-2 text-sm text-danger">{err}</p>}
      <div className="mt-4"><Button variant="primary" loading={busy} disabled={bad} onClick={() => void go()}>Run demo</Button></div>
      {out && (
        <div className="mt-5 space-y-3" aria-live="polite">
          <dl className="grid grid-cols-2 gap-3 text-sm sm:grid-cols-4">
            {([["Optimised energy", out.energy.toFixed(6)], ["Exact ground energy", out.exact_ground_energy.toFixed(6)], ["Absolute error", out.abs_error.toExponential(2)], ["Iterations", `${out.iterations}${out.converged ? " (converged)" : " (not converged)"}`]] as const).map(([k, v]) => (
              <div key={k}><dt className="text-xs text-muted">{k}</dt><dd className="tabular-nums">{v}</dd></div>
            ))}
          </dl>
          <p className="text-xs text-muted">Mode: {out.mode}{out.simulated ? " (simulated)" : ""}. Energy history has {out.history.length} points, from {out.history[0]?.toFixed(4)} to {out.history[out.history.length - 1]?.toFixed(4)}.</p>
        </div>
      )}
    </Card>
  );
}

export function ProvidersPanel() {
  const q = usePolling((s) => quantumApi.providers(s));
  return (
    <div className="space-y-5">
      <Card>
        <CardHeader title="Providers" description="Availability is reported by the server at request time." />
        {q.loading && !q.data ? <LoadingState label="Loading providers" lines={2} />
          : q.error && !q.data ? <ErrBox error={q.error} onRetry={() => void q.refetch()} />
          : !q.data || q.data.length === 0 ? <EmptyState title="No providers reported" />
          : <ul className="grid gap-3 md:grid-cols-2 xl:grid-cols-3">{q.data.map((p) => <ProviderCard key={p.name} p={p} />)}</ul>}
      </Card>
      <CrossCheck />
      <Vqe />
    </div>
  );
}
