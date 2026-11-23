"use client";

import { useState } from "react";
import { Button } from "@/components/ui/Button";
import { Dialog } from "@/components/ui/Dialog";
import { Field, Input } from "@/components/ui/Input";
import { useToast } from "@/components/ui/Toast";
import { shellRequest, ShellApiError, type ShellStop } from "./shell-api";
import type { Section } from "./useShellData";

/** Global STOP. State comes from the server; the button only requests a change and then re-reads. */
export function StopSwitch({ stop, canStop, onChanged }: { stop: Section<ShellStop>; canStop: boolean; onChanged: () => void }) {
  const { toast } = useToast();
  const [open, setOpen] = useState(false);
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);

  if (!stop.loaded) return <Button size="sm" variant="ghost" disabled>STOP…</Button>;
  if (stop.error || !stop.data) {
    return <span className="text-xs text-warm" title={stop.error?.message}>STOP state unavailable</span>;
  }
  const active = stop.data.active;

  async function submit() {
    setBusy(true);
    setErr(null);
    try {
      if (active) await shellRequest("/security/stop/release", { method: "POST" });
      else await shellRequest("/security/stop", { method: "POST", body: { scope: "all", reason: reason.trim() } });
      toast(active ? "STOP released." : "STOP engaged.", active ? "ok" : "info");
      setOpen(false);
      setReason("");
      onChanged();
    } catch (e) {
      const ae = e instanceof ShellApiError ? e : null;
      setErr(`${ae?.message ?? "Request failed."}${ae?.requestId ? ` (request id ${ae.requestId})` : ""}`);
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <Button
        size="sm"
        variant={active ? "secondary" : "danger"}
        disabled={!canStop}
        title={canStop ? undefined : "Requires the security:stop permission"}
        onClick={() => setOpen(true)}
        className={active ? "border-danger text-danger" : undefined}
      >
        {active ? "STOP active · release" : "STOP"}
      </Button>
      <Dialog
        open={open}
        onClose={() => setOpen(false)}
        title={active ? "Release STOP?" : "Engage STOP?"}
        description={
          active
            ? `Engaged${stop.data.reason ? `: ${stop.data.reason}` : ""}. Releasing lets generation and tasks run again.`
            : "Halts model calls and task execution for this tenant until released. In-flight work is cancelled cooperatively."
        }
        footer={
          <>
            <Button variant="ghost" onClick={() => setOpen(false)}>Cancel</Button>
            <Button
              variant={active ? "primary" : "danger"}
              loading={busy}
              disabled={!active && reason.trim().length < 3}
              onClick={() => void submit()}
            >
              {active ? "Release STOP" : "Engage STOP"}
            </Button>
          </>
        }
      >
        {!active && (
          <Field label="Reason (recorded in the audit log)">
            {(p) => <Input {...p} value={reason} maxLength={500} onChange={(e) => setReason(e.target.value)} autoFocus />}
          </Field>
        )}
        {err && <p role="alert" className="mt-3 text-sm text-danger">{err}</p>}
      </Dialog>
    </>
  );
}
