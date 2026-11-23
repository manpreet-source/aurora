"use client";
import { useState } from "react";
import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { Card, CardHeader } from "@/components/ui/Card";
import { Dialog } from "@/components/ui/Dialog";
import { EmptyState } from "@/components/ui/EmptyState";
import { Field, Input, Textarea } from "@/components/ui/Input";
import { Table, TBody, Td, Th, THead, Tr } from "@/components/ui/Table";
import { useToast } from "@/components/ui/Toast";
import { formatRelative } from "@/lib/format";
import { selfApi, toErr, useLoad, usePaged, type CandidateKind, type ErrInfo, type ProposalOut, type Stage } from "./api";
import { EvidenceBlock } from "./Evidence";
import { ApprovalPicker, ErrBox, Json, LoadingState, LoadMore, label, mono, Select, StageBadge, STAGES, StageTracker } from "./shared";

export interface Caps { propose: boolean; review: boolean; approve: boolean; release: boolean; rollback: boolean; userId: string | null }

/** Forward steps reachable through /advance. security_review -> approval happens via /approve; deployment via releases. */
const NEXT: Partial<Record<Stage, Stage>> = { observation: "diagnosis", diagnosis: "proposal", proposal: "experiment", experiment: "benchmark", benchmark: "security_review" };
const TERMINAL: Stage[] = ["rejected", "rolled_back", "completed"];
const stageOptions = [["", "All stages"], ...[...STAGES, "rejected", "rolled_back"].map((s) => [s, label(s)] as const)] as ReadonlyArray<readonly [string, string]>;
const KINDS: ReadonlyArray<readonly [string, string]> = [["prompt", "Prompt (deployable)"], ["config", "Config (deployable)"], ["routing", "Routing (deployable)"], ["code", "Code (sandbox only, never deployed)"]];

export function ProposalsPanel({ caps, onStartRelease }: { caps: Caps; onStartRelease: (proposalId: string, approvalId: string | null) => void }) {
  const [stage, setStage] = useState("");
  const [sel, setSel] = useState<string | null>(null);
  const [creating, setCreating] = useState(false);
  const p = usePaged((c, s) => selfApi.proposals({ cursor: c, stage: stage || undefined }, s), `prop:${stage}`);
  return (
    <Card>
      <CardHeader
        title="Improvement proposals"
        description="Each proposal links to real observations and moves through gated stages. The proposer can never approve their own proposal; code candidates run in the sandbox only."
        actions={<div className="flex items-end gap-2"><Select label="Stage" value={stage} onChange={setStage} options={stageOptions} />{caps.propose && <Button variant="primary" onClick={() => setCreating(true)}>New proposal</Button>}</div>}
      />
      {p.loading && p.items.length === 0 ? <LoadingState label="Loading proposals" /> : p.error && p.items.length === 0 ? <ErrBox error={p.error} onRetry={p.reload} /> :
        p.items.length === 0 ? <EmptyState title="No proposals" description="Create one from observed weaknesses. A proposal requires at least one real observation." /> : (
        <>
          <Table caption="Proposals">
            <THead><Tr><Th>Title</Th><Th>Stage</Th><Th>Kind</Th><Th>Target</Th><Th>Updated</Th><Th><span className="sr-only">Open</span></Th></Tr></THead>
            <TBody>
              {p.items.map((x) => (
                <Tr key={x.id}>
                  <Td className="max-w-xs font-medium">{x.title}</Td>
                  <Td><StageBadge s={x.stage} /></Td>
                  <Td>{x.kind}{!x.deployable && <Badge className="ml-1" tone="neutral">not deployable</Badge>}</Td>
                  <Td className="font-mono text-xs">{x.target}</Td>
                  <Td className="whitespace-nowrap text-xs text-muted">{formatRelative(x.updated_at)}</Td>
                  <Td><Button size="sm" onClick={() => setSel(x.id)} aria-label={`Open proposal ${x.title}`}>Open</Button></Td>
                </Tr>
              ))}
            </TBody>
          </Table>
          <LoadMore p={p} />
        </>
      )}
      {creating && <CreateDialog onClose={() => setCreating(false)} onCreated={(x) => { setCreating(false); setSel(x.id); p.reload(); }} />}
      {sel && <DetailDialog id={sel} caps={caps} onClose={() => setSel(null)} onChanged={p.reload} onStartRelease={onStartRelease} />}
    </Card>
  );
}

function CreateDialog({ onClose, onCreated }: { onClose: () => void; onCreated: (p: ProposalOut) => void }) {
  const obs = usePaged((c, s) => selfApi.observations({ cursor: c }, s), "obs-for-create");
  const [picked, setPicked] = useState<string[]>([]);
  const [title, setTitle] = useState("");
  const [diagnosis, setDiagnosis] = useState("");
  const [kind, setKind] = useState<CandidateKind>("prompt");
  const [target, setTarget] = useState("");
  const [change, setChange] = useState('{\n  \n}');
  const [rationale, setRationale] = useState("");
  const [err, setErr] = useState<ErrInfo | null>(null);
  const [busy, setBusy] = useState(false);
  const { toast } = useToast();

  let parsed: Record<string, unknown> | null = null;
  let changeErr: string | null = null;
  try {
    const v: unknown = JSON.parse(change);
    if (typeof v === "object" && v !== null && !Array.isArray(v)) parsed = v as Record<string, unknown>; else changeErr = "Must be a JSON object";
  } catch { changeErr = "Not valid JSON"; }
  const valid = title.trim().length > 0 && diagnosis.trim().length >= 10 && picked.length > 0 && target.trim().length > 0 && parsed !== null;

  async function submit() {
    if (!parsed) return;
    setBusy(true); setErr(null);
    try {
      const r = await selfApi.createProposal({ title: title.trim(), observation_ids: picked, diagnosis: diagnosis.trim(), kind, target: target.trim(), change: parsed, rationale: rationale.trim() });
      toast("Proposal created.", "ok");
      onCreated(r);
    } catch (e) { setErr(toErr(e)); } finally { setBusy(false); }
  }

  return (
    <Dialog open onClose={onClose} title="New improvement proposal" description="Link real observations, state the diagnosis, and describe the candidate change. Nothing is deployed by creating a proposal."
      footer={<><Button onClick={onClose}>Cancel</Button><Button variant="primary" loading={busy} disabled={!valid} onClick={() => void submit()}>Create proposal</Button></>}>
      <div className="space-y-4">
        <fieldset>
          <legend className="text-xs font-medium text-muted">Observations (select at least one)</legend>
          <div className="mt-1.5 max-h-44 space-y-1 overflow-auto rounded-lg border border-line p-2">
            {obs.loading && obs.items.length === 0 ? <p className="text-xs text-muted">Loading observations...</p> : obs.error && obs.items.length === 0 ? <p className="text-xs text-danger">{obs.error.message}</p> :
              obs.items.length === 0 ? <p className="text-xs text-muted">No observations exist. Run a scan first.</p> :
              obs.items.map((o) => (
                <label key={o.id} className="flex items-start gap-2 text-xs">
                  <input type="checkbox" className="mt-0.5" checked={picked.includes(o.id)} onChange={(e) => setPicked((x) => (e.target.checked ? [...x, o.id] : x.filter((i) => i !== o.id)))} />
                  <span><span className="text-muted">{label(o.source)}:</span> {o.summary}</span>
                </label>
              ))}
            <LoadMore p={obs} />
          </div>
        </fieldset>
        <Field label="Title">{(f) => <Input {...f} value={title} maxLength={200} onChange={(e) => setTitle(e.target.value)} />}</Field>
        <Field label="Diagnosis" hint="At least 10 characters. What went wrong, per the observations?" error={diagnosis.length > 0 && diagnosis.trim().length < 10 ? "Too short" : null}>{(f) => <Textarea {...f} value={diagnosis} onChange={(e) => setDiagnosis(e.target.value)} />}</Field>
        <div className="grid gap-3 sm:grid-cols-2">
          <Select label="Candidate kind" value={kind} onChange={(v) => setKind(v as CandidateKind)} options={KINDS} />
          <Field label="Target" hint="e.g. agent:researcher.system_prompt or routing.policy">{(f) => <Input {...f} value={target} maxLength={120} onChange={(e) => setTarget(e.target.value)} />}</Field>
        </div>
        <Field label="Change (JSON object)" error={changeErr} hint="Security policies, permissions, approvals and audit can never be targets; the server refuses them.">{(f) => <Textarea {...f} className="font-mono text-xs" value={change} onChange={(e) => setChange(e.target.value)} spellCheck={false} />}</Field>
        <Field label="Rationale (optional)">{(f) => <Textarea {...f} value={rationale} onChange={(e) => setRationale(e.target.value)} />}</Field>
        {err && <ErrBox error={err} title="Could not create proposal" />}
      </div>
    </Dialog>
  );
}

function DetailDialog({ id, caps, onClose, onChanged, onStartRelease }: { id: string; caps: Caps; onClose: () => void; onChanged: () => void; onStartRelease: (pid: string, aid: string | null) => void }) {
  const pr = useLoad((s) => selfApi.proposal(id, s), `proposal:${id}`);
  const ev = useLoad((s) => selfApi.evidence(id, s), `evidence:${id}`);
  const suites = useLoad((s) => selfApi.suites(s), "suites");
  const [err, setErr] = useState<ErrInfo | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [chosen, setChosen] = useState<string[]>([]);
  const [verdict, setVerdict] = useState<"pass" | "fail">("pass");
  const [findings, setFindings] = useState("");
  const [notes, setNotes] = useState("");
  const [approvalId, setApprovalId] = useState("");
  const [reason, setReason] = useState("");
  const [code, setCode] = useState("");
  const [tests, setTests] = useState("");
  const [sandboxMsg, setSandboxMsg] = useState<string | null>(null);
  const { toast } = useToast();
  const x = pr.data;
  const own = !!x && x.proposed_by === caps.userId;
  const ended = !!x && TERMINAL.includes(x.stage);

  async function run<T>(key: string, fn: () => Promise<T>, ok: string) {
    setBusy(key); setErr(null);
    try { await fn(); toast(ok, "ok"); pr.reload(); ev.reload(); onChanged(); } catch (e) { setErr(toErr(e)); } finally { setBusy(null); }
  }

  return (
    <Dialog open onClose={onClose} title={x?.title ?? "Proposal"} description="Evidence below is the stored record; empty sections mean that step has not happened yet." footer={<Button onClick={onClose}>Close</Button>}>
      {pr.loading && !x ? <LoadingState label="Loading proposal" /> : pr.error && !x ? <ErrBox error={pr.error} onRetry={pr.reload} /> : x && (
        <div className="space-y-5">
          <StageTracker stage={x.stage} />
          <dl className="grid gap-x-4 gap-y-2 text-sm sm:grid-cols-2">
            <div><dt className="text-xs text-muted">Kind / target</dt><dd>{x.kind} <span className="font-mono text-xs">{x.target}</span></dd></div>
            <div><dt className="text-xs text-muted">Deployable</dt><dd>{x.deployable ? "Yes, after bound approval and a staged release" : "No: code candidates run in the sandbox only"}</dd></div>
            <div className="sm:col-span-2"><dt className="text-xs text-muted">Diagnosis</dt><dd className="whitespace-pre-wrap">{x.diagnosis}</dd></div>
            {x.rationale && <div className="sm:col-span-2"><dt className="text-xs text-muted">Rationale</dt><dd className="whitespace-pre-wrap">{x.rationale}</dd></div>}
            {x.rejection_reason && <div className="sm:col-span-2"><dt className="text-xs text-muted">Rejection reason</dt><dd className="text-danger">{x.rejection_reason}</dd></div>}
            <div className="sm:col-span-2"><dt className="text-xs text-muted">Proposed change</dt><dd><pre className={`${mono} whitespace-pre-wrap`}>{JSON.stringify(x.change, null, 2)}</pre></dd></div>
            <div><dt className="text-xs text-muted">Proposed by</dt><dd className={mono}>{x.proposed_by}{own ? " (you)" : ""}</dd></div>
            <div><dt className="text-xs text-muted">Approved by</dt><dd className={mono}>{x.approved_by ?? "not approved"}</dd></div>
          </dl>

          <h3 className="text-sm font-semibold">Evidence</h3>
          {ev.loading && !ev.data ? <LoadingState label="Loading evidence" lines={2} /> : ev.error && !ev.data ? <ErrBox error={ev.error} onRetry={ev.reload} title="Could not load evidence" /> : ev.data && (
            <div className="space-y-4">
              <section aria-label="Linked observations"><h4 className="text-xs font-semibold uppercase tracking-wide text-muted">Observations ({ev.data.observations.length})</h4>
                <ul className="mt-1 list-disc pl-5 text-xs text-muted">{ev.data.observations.map((o) => <li key={o.id}>{o.summary}</li>)}</ul></section>
              <EvidenceBlock title="Baseline benchmark" data={ev.data.baseline} empty="No baseline run recorded." />
              <EvidenceBlock title="Candidate benchmark" data={ev.data.candidate} empty="No candidate run recorded." />
              <EvidenceBlock title="Baseline vs candidate" data={ev.data.comparison} empty="No comparison yet: needs both a baseline and a candidate run." />
              {x.kind === "code" && <EvidenceBlock title="Sandbox run" data={ev.data.sandbox} empty="No sandbox run recorded." />}
              <EvidenceBlock title="Security review" data={ev.data.security_review} empty="No security review recorded." />
              {ev.data.stage_history.length > 0 && <Json value={ev.data.stage_history} summary={`Stage history (${ev.data.stage_history.length})`} />}
            </div>
          )}

          {err && <ErrBox error={err} title="Action failed" />}
          {!ended && (
            <div className="space-y-5 border-t border-line pt-4">
              <h3 className="text-sm font-semibold">Actions</h3>
              {caps.propose && NEXT[x.stage] && (
                <div><Button loading={busy === "adv"} onClick={() => void run("adv", () => selfApi.advance(x.id, { to_stage: NEXT[x.stage] as Stage }), "Advanced.")}>Advance to {label(NEXT[x.stage] as string)}</Button>
                  <p className="mt-1 text-xs text-muted">The server checks the gate for the next stage and refuses if its evidence is missing.</p></div>
              )}
              {caps.propose && x.kind !== "code" && (x.stage === "proposal" || x.stage === "experiment") && (
                <form className="space-y-2" onSubmit={(e) => { e.preventDefault(); void run("exp", () => selfApi.experiment(x.id, { suite_keys: chosen }), "Benchmark runs started."); }}>
                  <fieldset><legend className="text-xs font-medium text-muted">Run baseline and candidate benchmarks on suites</legend>
                    <div className="mt-1 flex flex-wrap gap-3">
                      {suites.loading ? <span className="text-xs text-muted">Loading suites...</span> : suites.error ? <span className="text-xs text-danger">{suites.error.message}</span> : (suites.data ?? []).length === 0 ? <span className="text-xs text-muted">No suites registered.</span> :
                        (suites.data ?? []).map((s) => (
                          <label key={s.key} className="flex items-center gap-1.5 text-xs"><input type="checkbox" checked={chosen.includes(s.key)} onChange={(e) => setChosen((c) => (e.target.checked ? [...c, s.key] : c.filter((k) => k !== s.key)))} />{s.key}</label>
                        ))}
                    </div></fieldset>
                  <Button type="submit" loading={busy === "exp"} disabled={chosen.length === 0}>Run experiment</Button>
                </form>
              )}
              {caps.propose && x.kind === "code" && (x.stage === "proposal" || x.stage === "experiment") && (
                <form className="space-y-2" onSubmit={(e) => { e.preventDefault(); setSandboxMsg(null); void run("sbx", async () => { const r = await selfApi.sandbox(x.id, { code, tests: tests || null }); setSandboxMsg(`Sandbox ${r.status} on backend ${r.backend}${r.refused_reason ? `: ${r.refused_reason}` : ""}`); }, "Sandbox run recorded."); }}>
                  <p className="text-xs text-muted">Generated code runs only inside the sandbox module and is never deployed.</p>
                  <Field label="Candidate code">{(f) => <Textarea {...f} className="font-mono text-xs" value={code} onChange={(e) => setCode(e.target.value)} spellCheck={false} />}</Field>
                  <Field label="Tests (optional)">{(f) => <Textarea {...f} className="font-mono text-xs" value={tests} onChange={(e) => setTests(e.target.value)} spellCheck={false} />}</Field>
                  <Button type="submit" loading={busy === "sbx"} disabled={!code.trim()}>Run in sandbox</Button>
                  {sandboxMsg && <p role="status" className="text-xs text-muted">{sandboxMsg}</p>}
                </form>
              )}
              {caps.review && (x.stage === "benchmark" || x.stage === "security_review") && (
                <form className="space-y-2" onSubmit={(e) => { e.preventDefault(); void run("rev", () => selfApi.securityReview(x.id, { verdict, findings: findings.split("\n").map((l) => l.trim()).filter(Boolean), notes }), "Security review recorded."); }}>
                  <h4 className="text-xs font-semibold uppercase tracking-wide text-muted">Record security review</h4>
                  {own && <p className="text-xs text-warm">You proposed this, so the server will refuse your review (separation of duties).</p>}
                  <Select label="Verdict" value={verdict} onChange={(v) => setVerdict(v as "pass" | "fail")} options={[["pass", "Pass: no blocking findings"], ["fail", "Fail: blocking findings"]]} />
                  <Field label="Findings (one per line)">{(f) => <Textarea {...f} className="min-h-16" value={findings} onChange={(e) => setFindings(e.target.value)} />}</Field>
                  <Field label="Notes">{(f) => <Textarea {...f} className="min-h-16" value={notes} onChange={(e) => setNotes(e.target.value)} />}</Field>
                  <Button type="submit" loading={busy === "rev"} disabled={own}>Record review</Button>
                </form>
              )}
              {caps.approve && (x.stage === "security_review" || x.stage === "approval") && (
                <form className="space-y-2" onSubmit={(e) => { e.preventDefault(); void run("apr", () => selfApi.approve(x.id, { approval_id: approvalId }), "Proposal approved."); }}>
                  <h4 className="text-xs font-semibold uppercase tracking-wide text-muted">Approve with bound security approval</h4>
                  {own && <p className="text-xs text-warm">You proposed this, so you cannot approve it.</p>}
                  <Field label="Approval id">{(f) => <ApprovalPicker id={f.id} value={approvalId} onChange={setApprovalId} />}</Field>
                  <Button type="submit" variant="primary" loading={busy === "apr"} disabled={own || !approvalId}>Approve</Button>
                </form>
              )}
              {caps.review && (
                <form className="space-y-2" onSubmit={(e) => { e.preventDefault(); void run("rej", () => selfApi.reject(x.id, { reason: reason.trim() }), "Proposal rejected."); }}>
                  <Field label="Reject with reason (min 3 characters)">{(f) => <Input {...f} value={reason} onChange={(e) => setReason(e.target.value)} />}</Field>
                  <Button type="submit" variant="danger" loading={busy === "rej"} disabled={reason.trim().length < 3}>Reject proposal</Button>
                </form>
              )}
              {caps.release && x.deployable && x.approved_by && !x.release_id && (
                <Button onClick={() => { onStartRelease(x.id, x.approval_id ?? null); onClose(); }}>Start staged release...</Button>
              )}
            </div>
          )}
          {x.release_id && <p className="text-xs text-muted">Release: <span className="font-mono">{x.release_id}</span> (see Releases tab)</p>}
        </div>
      )}
    </Dialog>
  );
}
