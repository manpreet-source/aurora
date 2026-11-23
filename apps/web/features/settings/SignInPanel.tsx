"use client";
import { useState } from "react";
import { Button } from "@/components/ui/Button";
import { Card, CardHeader } from "@/components/ui/Card";
import { Field, Input } from "@/components/ui/Input";
import { useToast } from "@/components/ui/Toast";
import type { MeOut } from "@/lib/api/types";
import { extApi } from "./extApi";
import { MfaCard } from "./MfaCard";
import { SessionsCard } from "./SessionsCard";
import { errMessage } from "./shared";

function ResetCard({ email }: { email: string }) {
  const { toast } = useToast();
  const [sent, setSent] = useState(false);
  const [token, setToken] = useState("");
  const [pw, setPw] = useState("");
  const [busy, setBusy] = useState<"send" | "reset" | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const valid = token.trim().length >= 20 && pw.length >= 10;

  async function send() {
    setBusy("send"); setErr(null);
    try { await extApi.forgot(email); setSent(true); } catch (e) { setErr(errMessage(e)); } finally { setBusy(null); }
  }
  async function reset() {
    setBusy("reset"); setErr(null);
    try { await extApi.reset(token.trim(), pw); toast("Password reset. Sign in again with the new password.", "ok"); setToken(""); setPw(""); }
    catch (e) { setErr(errMessage(e)); } finally { setBusy(null); }
  }
  return (
    <Card>
      <CardHeader title="Password reset" description="Request a single-use, expiring reset token. No email is sent: the token is delivered to the in-app notification inbox of the account." />
      <div className="max-w-md space-y-4">
        <div className="space-y-2">
          <p className="text-sm text-muted">Request a token for <span className="font-medium text-text">{email}</span>.</p>
          <Button onClick={send} loading={busy === "send"}>Request reset token</Button>
          {sent && <p role="status" className="text-sm text-muted">If the account exists, a token was issued. Look in the notification inbox.</p>}
        </div>
        <form onSubmit={(e) => { e.preventDefault(); void reset(); }} className="space-y-3 border-t border-line pt-4">
          <Field label="Reset token">{(p) => <Input {...p} autoComplete="off" spellCheck={false} value={token} onChange={(e) => setToken(e.target.value)} />}</Field>
          <Field label="New password" hint="At least 10 characters." error={pw && pw.length < 10 ? "Too short." : null}>{(p) => <Input {...p} type="password" autoComplete="new-password" value={pw} onChange={(e) => setPw(e.target.value)} />}</Field>
          {err && <p role="alert" className="text-sm text-danger">{err}</p>}
          <Button type="submit" variant="primary" loading={busy === "reset"} disabled={!valid}>Reset password</Button>
        </form>
      </div>
    </Card>
  );
}

export function SignInPanel({ me }: { me: MeOut }) {
  return (
    <div className="space-y-4">
      <MfaCard />
      <SessionsCard />
      <ResetCard email={me.user.email} />
    </div>
  );
}
