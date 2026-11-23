"use client";
import { useState } from "react";
import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { Card, CardHeader } from "@/components/ui/Card";
import { Field, Input } from "@/components/ui/Input";
import { useToast } from "@/components/ui/Toast";
import { api } from "@/lib/api/endpoints";
import { useApiQuery } from "@/lib/api/hooks/use-polling";
import type { MeOut } from "@/lib/api/types";
import { Async, errMessage, Stat } from "./shared";

function Password() {
  const { toast } = useToast();
  const [cur, setCur] = useState("");
  const [next, setNext] = useState("");
  const [again, setAgain] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const mismatch = again !== "" && again !== next;
  const valid = cur !== "" && next.length >= 10 && next === again && next !== cur;
  async function submit() {
    setBusy(true);
    setErr(null);
    try {
      await api.auth.changePassword({ current_password: cur, new_password: next });
      toast("Password changed. Other sessions were signed out.", "ok");
      setCur(""); setNext(""); setAgain("");
    } catch (e) {
      setErr(errMessage(e));
    } finally {
      setBusy(false);
    }
  }
  return (
    <form onSubmit={(e) => { e.preventDefault(); void submit(); }} className="max-w-md space-y-3">
      <Field label="Current password">{(p) => <Input {...p} type="password" autoComplete="current-password" value={cur} onChange={(e) => setCur(e.target.value)} />}</Field>
      <Field label="New password" hint="At least 10 characters." error={next && next.length < 10 ? "Too short." : null}>{(p) => <Input {...p} type="password" autoComplete="new-password" value={next} onChange={(e) => setNext(e.target.value)} />}</Field>
      <Field label="Repeat new password" error={mismatch ? "Does not match." : null}>{(p) => <Input {...p} type="password" autoComplete="new-password" value={again} onChange={(e) => setAgain(e.target.value)} />}</Field>
      {err && <p role="alert" className="text-sm text-danger">{err}</p>}
      <Button type="submit" variant="primary" loading={busy} disabled={!valid}>Change password</Button>
    </form>
  );
}

function Profile({ me }: { me: MeOut }) {
  return (
    <dl className="grid grid-cols-2 gap-4 sm:grid-cols-4">
      <Stat label="Name" value={me.user.display_name} />
      <Stat label="Email" value={me.user.email} />
      <Stat label="Workspace" value={me.tenant.name} />
      <Stat label="Roles" value={me.user.roles.join(", ") || "none"} />
    </dl>
  );
}

export function AccountPanel({ me }: { me: MeOut }) {
  const version = useApiQuery((s) => api.system.version(s), []);
  return (
    <div className="space-y-4">
      <Card><CardHeader title="Profile" /><Profile me={me} /></Card>
      <Card><CardHeader title="Change password" description="Signs out all your other sessions." /><Password /></Card>
      <Card>
        <CardHeader title="Your permissions" description="Granted by your roles and checked on the server for every request." />
        <div className="flex flex-wrap gap-1.5">{me.permissions.map((p) => <Badge key={p}><span className="font-mono">{p}</span></Badge>)}</div>
      </Card>
      <Card>
        <CardHeader title="About this deployment" />
        <Async q={version} label="Version info">
          {(v) => (
            <dl className="grid grid-cols-2 gap-4 sm:grid-cols-4">
              <Stat label="Version" value={v.version} />
              <Stat label="Environment" value={v.environment} />
              <Stat label="Python" value={v.python} />
              <Stat label="Commit" value={v.commit ?? "unavailable"} />
            </dl>
          )}
        </Async>
      </Card>
    </div>
  );
}
