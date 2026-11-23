"use client";
import { useState } from "react";
import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { Card, CardHeader } from "@/components/ui/Card";
import { Dialog } from "@/components/ui/Dialog";
import { Field, Input } from "@/components/ui/Input";
import { useToast } from "@/components/ui/Toast";
import { useApiQuery } from "@/lib/api/hooks/use-polling";
import { formatDateTime } from "@/lib/format";
import { extApi, type MfaEnroll } from "./extApi";
import { Async, errMessage } from "./shared";

const CODE = /^\d{6,8}$/;

function RecoveryCodes({ codes, onDone }: { codes: string[]; onDone: () => void }) {
  const [saved, setSaved] = useState(false);
  return (
    <div className="space-y-3">
      <p className="text-sm text-muted">Store these single-use recovery codes somewhere safe. They are shown only once and cannot be retrieved later.</p>
      <ul className="grid grid-cols-2 gap-2 rounded-lg border border-line-strong bg-bg-2 p-3 font-mono text-sm" aria-label="Recovery codes">
        {codes.map((c) => <li key={c}>{c}</li>)}
      </ul>
      <div className="flex flex-wrap items-center gap-3">
        <Button size="sm" onClick={() => void navigator.clipboard?.writeText(codes.join("\n"))}>Copy codes</Button>
        <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={saved} onChange={(e) => setSaved(e.target.checked)} className="size-4 accent-accent" />I have saved these codes</label>
        <Button size="sm" variant="primary" disabled={!saved} onClick={onDone}>Done</Button>
      </div>
    </div>
  );
}

function Enrol({ onDone }: { onDone: () => void }) {
  const { toast } = useToast();
  const [enrol, setEnrol] = useState<MfaEnroll | null>(null);
  const [code, setCode] = useState("");
  const [codes, setCodes] = useState<string[] | null>(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);

  async function start() {
    setBusy(true); setErr(null);
    try { setEnrol(await extApi.mfaEnroll()); } catch (e) { setErr(errMessage(e)); } finally { setBusy(false); }
  }
  async function verify() {
    setBusy(true); setErr(null);
    try {
      const r = await extApi.mfaVerify(code.trim());
      setCodes(r.recovery_codes); setEnrol(null); setCode("");
      toast("Two-factor authentication is on.", "ok");
    } catch (e) { setErr(errMessage(e)); } finally { setBusy(false); }
  }

  if (codes) return <RecoveryCodes codes={codes} onDone={() => { setCodes(null); onDone(); }} />;
  if (!enrol) {
    return (
      <div className="space-y-3">
        <p className="text-sm text-muted">Use an authenticator app (TOTP). Enrolment stays inactive until you confirm a code from the app.</p>
        {err && <p role="alert" className="text-sm text-danger">{err}</p>}
        <Button variant="primary" onClick={start} loading={busy}>Set up two-factor</Button>
      </div>
    );
  }
  return (
    <form onSubmit={(e) => { e.preventDefault(); void verify(); }} className="max-w-md space-y-3">
      <p className="text-sm text-muted">Add this account in your authenticator app using the setup key below, then enter the 6-digit code it shows. The key is displayed once.</p>
      <div className="rounded-lg border border-line-strong bg-bg-2 p-3">
        <p className="text-xs text-muted">Setup key ({enrol.issuer})</p>
        <p className="mt-1 select-all break-all font-mono text-sm" data-testid="mfa-secret">{enrol.secret}</p>
        <details className="mt-2 text-xs text-muted"><summary className="cursor-pointer">otpauth link</summary><p className="mt-1 select-all break-all font-mono">{enrol.otpauth_uri}</p></details>
      </div>
      <Field label="Code from your app" error={code && !CODE.test(code) ? "Enter the numeric code." : null}>
        {(p) => <Input {...p} inputMode="numeric" autoComplete="one-time-code" maxLength={8} value={code} onChange={(e) => setCode(e.target.value.replace(/\s/g, ""))} />}
      </Field>
      {err && <p role="alert" className="text-sm text-danger">{err}</p>}
      <div className="flex gap-2">
        <Button type="submit" variant="primary" loading={busy} disabled={!CODE.test(code)}>Verify and enable</Button>
        <Button variant="ghost" onClick={() => { setEnrol(null); setCode(""); }}>Cancel</Button>
      </div>
    </form>
  );
}

function Manage({ remaining, onChanged }: { remaining: number; onChanged: () => void }) {
  const { toast } = useToast();
  const [mode, setMode] = useState<"disable" | "recovery" | null>(null);
  const [pw, setPw] = useState("");
  const [code, setCode] = useState("");
  const [codes, setCodes] = useState<string[] | null>(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const close = () => { setMode(null); setPw(""); setCode(""); setErr(null); };

  async function submit() {
    setBusy(true); setErr(null);
    try {
      if (mode === "disable") { await extApi.mfaDisable(pw, code.trim()); toast("Two-factor authentication turned off.", "ok"); close(); onChanged(); }
      else { setCodes((await extApi.mfaRecovery(code.trim())).recovery_codes); close(); onChanged(); }
    } catch (e) { setErr(errMessage(e)); } finally { setBusy(false); }
  }

  if (codes) return <RecoveryCodes codes={codes} onDone={() => setCodes(null)} />;
  return (
    <div className="space-y-3">
      <p className="text-sm text-muted">
        {remaining} recovery code{remaining === 1 ? "" : "s"} remaining.{remaining <= 2 && <span className="text-warm"> Generate new codes soon.</span>}
      </p>
      <div className="flex flex-wrap gap-2">
        <Button onClick={() => setMode("recovery")}>New recovery codes</Button>
        <Button variant="danger" onClick={() => setMode("disable")}>Turn off</Button>
      </div>
      <Dialog
        open={mode !== null} onClose={close}
        title={mode === "disable" ? "Turn off two-factor" : "Generate new recovery codes"}
        description={mode === "disable" ? "Requires your password and a current code. Your sign-in will be less protected." : "Requires a current code. Existing recovery codes stop working."}
        footer={<><Button variant="ghost" onClick={close}>Cancel</Button>
          <Button variant={mode === "disable" ? "danger" : "primary"} loading={busy} disabled={code.trim().length < 6 || (mode === "disable" && !pw)} onClick={() => void submit()}>Confirm</Button></>}
      >
        <form onSubmit={(e) => { e.preventDefault(); void submit(); }} className="space-y-3">
          {mode === "disable" && <Field label="Password">{(p) => <Input {...p} type="password" autoComplete="current-password" value={pw} onChange={(e) => setPw(e.target.value)} />}</Field>}
          <Field label="Authenticator or recovery code">{(p) => <Input {...p} autoComplete="one-time-code" maxLength={32} value={code} onChange={(e) => setCode(e.target.value)} />}</Field>
          {err && <p role="alert" className="text-sm text-danger">{err}</p>}
        </form>
      </Dialog>
    </div>
  );
}

export function MfaCard() {
  const q = useApiQuery((s) => extApi.mfa(s), []);
  return (
    <Card>
      <CardHeader
        title="Two-factor authentication"
        description="A second step at sign-in using a time-based code."
        actions={q.data && <Badge tone={q.data.enabled ? "ok" : "warm"}>{q.data.enabled ? "on" : "off"}</Badge>}
      />
      <Async q={q} label="Two-factor status">
        {(m) => (
          <div className="space-y-3">
            {m.enabled && m.enrolled_at && <p className="text-xs text-muted">Enabled {formatDateTime(m.enrolled_at)}</p>}
            {m.enabled ? <Manage remaining={m.recovery_codes_remaining} onChanged={() => void q.refetch()} /> : <Enrol onDone={() => void q.refetch()} />}
          </div>
        )}
      </Async>
    </Card>
  );
}
