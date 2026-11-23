"use client";
import { useEffect, useMemo, useState } from "react";
import { Badge, Button, Card, CardHeader, Field, Input, Textarea } from "@/components/ui";
import { SimulatedBadge } from "@/components/shell/SimulatedBadge";
import { simApi, toErrorInfo, type ErrorInfo } from "./api";
import { ParamForm } from "./ParamForm";
import type { ScenarioOut, SimDomainOut } from "./types";
import { paramToText, parseParam } from "./util";

const MIN_TEXT = 20;

export function BuilderTab({
  domains, canRun, onSaved, onRun,
}: {
  domains: SimDomainOut[];
  canRun: boolean;
  onSaved: (s: ScenarioOut) => void;
  onRun: (s: ScenarioOut, seed: number) => Promise<void>;
}) {
  const [domainName, setDomainName] = useState(domains[0]?.name ?? "");
  const domain = useMemo(() => domains.find((d) => d.name === domainName) ?? null, [domains, domainName]);
  const [values, setValues] = useState<Record<string, string>>({});
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [assumptions, setAssumptions] = useState("");
  const [notes, setNotes] = useState("");
  const [seed, setSeed] = useState("0");
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [fieldErr, setFieldErr] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState<null | "validate" | "save" | "run">(null);
  const [err, setErr] = useState<ErrorInfo | null>(null);
  const [msg, setMsg] = useState<string | null>(null);

  // Reset parameter defaults and the (editable) documented assumptions whenever the domain changes.
  useEffect(() => {
    if (!domain) return;
    setValues(Object.fromEntries(domain.parameters.map((p) => [p.name, paramToText(p.default)])));
    setAssumptions(domain.assumptions);
    setNotes("");
    setErrors({});
    setFieldErr({});
    setMsg(null);
    setErr(null);
  }, [domain]);

  const grouped = useMemo(() => {
    const m = new Map<string, SimDomainOut[]>();
    for (const d of domains) m.set(d.category, [...(m.get(d.category) ?? []), d]);
    return [...m.entries()];
  }, [domains]);

  function build(): { body: Parameters<typeof simApi.create>[0] } | null {
    if (!domain) return null;
    const pe: Record<string, string> = {};
    const parameters: Record<string, unknown> = {};
    for (const p of domain.parameters) {
      const r = parseParam(p, values[p.name] ?? "");
      if (r.ok) parameters[p.name] = r.value; else pe[p.name] = r.error;
    }
    const fe: Record<string, string> = {};
    if (!name.trim()) fe.name = "Name is required.";
    if (assumptions.trim().length < MIN_TEXT) fe.assumptions = `State what the model assumes or ignores (at least ${MIN_TEXT} characters).`;
    if (notes.trim().length < MIN_TEXT) fe.notes = `Say how results can be checked (at least ${MIN_TEXT} characters).`;
    setErrors(pe);
    setFieldErr(fe);
    if (Object.keys(pe).length || Object.keys(fe).length) return null;
    return { body: { name: name.trim(), domain: domain.name, parameters, assumptions: assumptions.trim(), validation_notes: notes.trim(), description: description.trim() } };
  }

  async function validate() {
    const b = build();
    if (!b) return;
    setBusy("validate"); setErr(null); setMsg(null);
    try {
      const r = await simApi.validate(b.body);
      if (r.valid) setMsg("Server validation passed. Parameters are accepted by the domain model.");
      else setErr({ message: `Server rejected the scenario: ${r.errors.join("; ")}`, requestId: null, status: 422 });
    } catch (e) { setErr(toErrorInfo(e)); } finally { setBusy(null); }
  }

  async function save(thenRun: boolean) {
    const b = build();
    if (!b) return;
    const seedN = Number(seed);
    if (thenRun && !Number.isInteger(seedN)) { setFieldErr((f) => ({ ...f, seed: "Seed must be a whole number." })); return; }
    setBusy(thenRun ? "run" : "save"); setErr(null); setMsg(null);
    try {
      const s = await simApi.create(b.body);
      onSaved(s);
      if (thenRun) await onRun(s, seedN);
      else setMsg(`Scenario "${s.name}" saved (v${s.version}). Run it from the Scenarios tab.`);
    } catch (e) { setErr(toErrorInfo(e)); } finally { setBusy(null); }
  }

  if (!domains.length) return null;
  return (
    <div className="grid gap-4 lg:grid-cols-[1fr_20rem]">
      <Card>
        <CardHeader title="Scenario builder" description="Pick a domain model, set its parameters, and state your assumptions. Parameter fields come from the domain schema." />
        <form className="space-y-5" onSubmit={(e) => { e.preventDefault(); void save(false); }} noValidate>
          <div className="grid gap-4 sm:grid-cols-2">
            <Field label="Domain model">
              {(ids) => (
                <select {...ids} value={domainName} onChange={(e) => setDomainName(e.target.value)} className="h-10 w-full rounded-lg border border-line-strong bg-bg-2 px-3 text-sm text-text">
                  {grouped.map(([cat, ds]) => (
                    <optgroup key={cat} label={cat}>
                      {ds.map((d) => <option key={d.name} value={d.name} disabled={d.availability === "unavailable"}>{d.label} ({d.name}){d.availability === "unavailable" ? " - unavailable" : ""}</option>)}
                    </optgroup>
                  ))}
                </select>
              )}
            </Field>
            <Field label="Scenario name" error={fieldErr.name}>
              {(ids) => <Input {...ids} value={name} maxLength={160} onChange={(e) => setName(e.target.value)} autoComplete="off" />}
            </Field>
          </div>
          <Field label="Description (optional)">
            {(ids) => <Input {...ids} value={description} maxLength={2000} onChange={(e) => setDescription(e.target.value)} autoComplete="off" />}
          </Field>
          <fieldset className="space-y-3">
            <legend className="text-sm font-semibold">Parameters</legend>
            {domain && <ParamForm params={domain.parameters} values={values} errors={errors} onChange={(n, v) => setValues((s) => ({ ...s, [n]: v }))} />}
          </fieldset>
          <Field label="Assumptions (required)" hint="Pre-filled with the documented assumptions of this domain model. Edit to add yours; it is stored with every run." error={fieldErr.assumptions}>
            {(ids) => <Textarea {...ids} value={assumptions} maxLength={8000} onChange={(e) => setAssumptions(e.target.value)} className="min-h-28" />}
          </Field>
          <Field label="Validation notes (required)" hint="How can these results be checked, for example against the closed-form checks listed on the right?" error={fieldErr.notes}>
            {(ids) => <Textarea {...ids} value={notes} maxLength={8000} onChange={(e) => setNotes(e.target.value)} />}
          </Field>
          {err && (
            <div role="alert" className="rounded-lg border border-danger/30 bg-danger/5 p-3 text-sm">
              <p className="text-danger">{err.message}</p>
              {err.requestId && <p className="mt-1 font-mono text-xs text-muted">request id: {err.requestId}</p>}
            </div>
          )}
          {msg && <p role="status" className="text-sm text-ok">{msg}</p>}
          <div className="flex flex-wrap items-end gap-3">
            <Button onClick={() => void validate()} loading={busy === "validate"} disabled={busy !== null}>Validate</Button>
            <Button type="submit" loading={busy === "save"} disabled={busy !== null || !canRun}>Save scenario</Button>
            <Field label="Seed" error={fieldErr.seed}>
              {(ids) => <Input {...ids} value={seed} onChange={(e) => setSeed(e.target.value)} inputMode="numeric" className="w-24" />}
            </Field>
            <Button variant="primary" onClick={() => void save(true)} loading={busy === "run"} disabled={busy !== null || !canRun}>Save and run</Button>
          </div>
          {!canRun && <p className="text-xs text-muted">Your role lacks the sim:run permission, so scenarios can be validated but not saved or run.</p>}
        </form>
      </Card>
      <aside aria-label="Domain details" className="space-y-4">
        {domain && (
          <Card>
            <CardHeader title={domain.label} actions={<Badge tone={domain.availability === "available" ? "ok" : "warm"}>{domain.availability}</Badge>} />
            <p className="text-xs uppercase tracking-wide text-muted">Documented assumptions</p>
            <p className="mt-1 text-sm">{domain.assumptions}</p>
            {domain.analytic_checks.length > 0 && (
              <>
                <p className="mt-4 text-xs uppercase tracking-wide text-muted">Closed-form checks</p>
                <ul className="mt-1 list-disc space-y-1 pl-5 text-sm">{domain.analytic_checks.map((c) => <li key={c}>{c}</li>)}</ul>
              </>
            )}
            {domain.detail && <p className="mt-4 text-sm text-muted">{domain.detail}</p>}
            <div className="mt-4"><SimulatedBadge label="model, not reality" /></div>
          </Card>
        )}
      </aside>
    </div>
  );
}
