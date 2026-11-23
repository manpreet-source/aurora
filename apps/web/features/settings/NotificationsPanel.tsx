"use client";
import { useEffect, useState } from "react";
import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { Card, CardHeader } from "@/components/ui/Card";
import { Dialog } from "@/components/ui/Dialog";
import { EmptyState } from "@/components/ui/EmptyState";
import { Field, Input } from "@/components/ui/Input";
import { Table, TBody, Td, Th, THead, Tr } from "@/components/ui/Table";
import { useToast } from "@/components/ui/Toast";
import { useApiQuery } from "@/lib/api/hooks/use-polling";
import { formatRelative } from "@/lib/format";
import { extApi, NOTIFICATION_KINDS, type ChannelPref, type NotificationKind, type Preferences, type Severity } from "./extApi";
import { Async, can, errMessage } from "./shared";

const SEVERITIES: Severity[] = ["info", "warning", "critical"];
const label = (k: string) => k.replace(/_/g, " ");

function Prefs({ initial, onSaved }: { initial: Preferences; onSaved: () => void }) {
  const { toast } = useToast();
  const withDefaults = (c: Preferences["channels"]) =>
    Object.fromEntries(NOTIFICATION_KINDS.map((k) => [k, c[k] ?? { in_app: true, webhook: false }])) as Record<string, ChannelPref>;
  const [channels, setChannels] = useState(() => withDefaults(initial.channels));
  const [min, setMin] = useState<Severity>(initial.min_severity);
  const [busy, setBusy] = useState(false);
  useEffect(() => { setChannels(withDefaults(initial.channels)); setMin(initial.min_severity); }, [initial]); // eslint-disable-line react-hooks/exhaustive-deps
  const dirty = JSON.stringify(channels) !== JSON.stringify(withDefaults(initial.channels)) || min !== initial.min_severity;

  const set = (k: string, ch: keyof ChannelPref, v: boolean) => setChannels((c) => ({ ...c, [k]: { ...c[k]!, [ch]: v } }));
  async function save() {
    setBusy(true);
    try { await extApi.savePrefs({ channels, min_severity: min }); toast("Notification preferences saved.", "ok"); onSaved(); }
    catch (e) { toast(errMessage(e), "error"); } finally { setBusy(false); }
  }
  return (
    <div className="space-y-4">
      <label className="flex max-w-xs flex-col gap-1 text-xs font-medium text-muted">
        Minimum severity
        <select value={min} onChange={(e) => setMin(e.target.value as Severity)} className="h-10 rounded-lg border border-line-strong bg-bg-2 px-2 text-sm font-normal text-text">
          {SEVERITIES.map((s) => <option key={s} value={s}>{s}</option>)}
        </select>
      </label>
      <Table caption="Notification channels per event kind">
        <THead><Tr><Th>Event</Th><Th>In-app</Th><Th>Webhook</Th></Tr></THead>
        <TBody>
          {NOTIFICATION_KINDS.map((k) => (
            <Tr key={k}>
              <Td className="capitalize">{label(k)}</Td>
              <Td><input type="checkbox" className="size-5 accent-accent" aria-label={`${label(k)}: in-app`} checked={channels[k]!.in_app} onChange={(e) => set(k, "in_app", e.target.checked)} /></Td>
              <Td><input type="checkbox" className="size-5 accent-accent" aria-label={`${label(k)}: webhook`} checked={channels[k]!.webhook} onChange={(e) => set(k, "webhook", e.target.checked)} /></Td>
            </Tr>
          ))}
        </TBody>
      </Table>
      <p className="text-xs text-muted">Webhook delivery only happens for kinds that also match a configured webhook. There is no email transport.</p>
      <Button variant="primary" loading={busy} disabled={!dirty} onClick={() => void save()}>Save preferences</Button>
    </div>
  );
}

function CreateWebhook({ open, onClose, onCreated }: { open: boolean; onClose: () => void; onCreated: () => void }) {
  const { toast } = useToast();
  const [url, setUrl] = useState("");
  const [secret, setSecret] = useState("");
  const [desc, setDesc] = useState("");
  const [kinds, setKinds] = useState<NotificationKind[]>([]);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const validUrl = /^https?:\/\/\S+$/.test(url.trim());
  const valid = validUrl && secret.length >= 16;
  async function create() {
    setBusy(true); setErr(null);
    try {
      await extApi.createWebhook({ url: url.trim(), secret, kinds, description: desc.trim() });
      toast("Webhook created.", "ok"); setUrl(""); setSecret(""); setDesc(""); setKinds([]); onClose(); onCreated();
    } catch (e) { setErr(errMessage(e)); } finally { setBusy(false); }
  }
  return (
    <Dialog open={open} onClose={onClose} title="Add webhook" description="Deliveries are HMAC-signed. The server blocks loopback, link-local and private addresses."
      footer={<><Button variant="ghost" onClick={onClose}>Cancel</Button><Button variant="primary" loading={busy} disabled={!valid} onClick={() => void create()}>Create</Button></>}>
      <div className="space-y-3">
        <Field label="URL" error={url && !validUrl ? "Must start with http:// or https://" : null}>{(p) => <Input {...p} type="url" value={url} onChange={(e) => setUrl(e.target.value)} />}</Field>
        <Field label="Signing secret" hint="At least 16 characters. Write-only: it is never shown again." error={secret && secret.length < 16 ? "Too short." : null}>{(p) => <Input {...p} type="password" autoComplete="off" value={secret} onChange={(e) => setSecret(e.target.value)} />}</Field>
        <Field label="Description">{(p) => <Input {...p} maxLength={200} value={desc} onChange={(e) => setDesc(e.target.value)} />}</Field>
        <fieldset>
          <legend className="text-xs font-medium text-muted">Event kinds (none selected = all)</legend>
          <div className="mt-1 grid grid-cols-2 gap-1">
            {NOTIFICATION_KINDS.map((k) => (
              <label key={k} className="flex items-center gap-2 text-sm capitalize">
                <input type="checkbox" className="size-4 accent-accent" checked={kinds.includes(k)} onChange={(e) => setKinds((x) => (e.target.checked ? [...x, k] : x.filter((y) => y !== k)))} />{label(k)}
              </label>
            ))}
          </div>
        </fieldset>
        {err && <p role="alert" className="text-sm text-danger">{err}</p>}
      </div>
    </Dialog>
  );
}

function Webhooks() {
  const q = useApiQuery((s) => extApi.webhooks(s), []);
  const { toast } = useToast();
  const [adding, setAdding] = useState(false);
  const [busy, setBusy] = useState<string | null>(null);
  async function test(id: string) {
    setBusy(id);
    try {
      const r = await extApi.testWebhook(id);
      toast(`Test delivery: ${r.status}${r.http_status ? ` (HTTP ${r.http_status})` : ""}${r.detail ? ` - ${r.detail}` : ""}`, r.status === "delivered" ? "ok" : "error");
      await q.refetch();
    } catch (e) { toast(errMessage(e), "error"); } finally { setBusy(null); }
  }
  async function remove(id: string) {
    setBusy(id);
    try { await extApi.deleteWebhook(id); toast("Webhook deleted.", "ok"); await q.refetch(); }
    catch (e) { toast(errMessage(e), "error"); } finally { setBusy(null); }
  }
  return (
    <Card>
      <CardHeader title="Webhooks" description="Signed HTTP deliveries of notifications to your own endpoints." actions={<Button size="sm" variant="primary" onClick={() => setAdding(true)}>Add webhook</Button>} />
      <Async q={q} label="Webhooks">
        {(rows) => rows.length === 0 ? <EmptyState title="No webhooks" description="Nothing is sent outside the app until you add one." /> : (
          <Table caption="Webhooks">
            <THead><Tr><Th>Endpoint</Th><Th>Kinds</Th><Th>Last delivery</Th><Th><span className="sr-only">Actions</span></Th></Tr></THead>
            <TBody>
              {rows.map((w) => (
                <Tr key={w.id}>
                  <Td><div className="break-all font-mono text-xs">{w.url}</div>{w.description && <div className="text-xs text-muted">{w.description}</div>}</Td>
                  <Td>{w.kinds.length === 0 ? "all" : w.kinds.map(label).join(", ")}</Td>
                  <Td><Badge tone={w.last_status === "delivered" ? "ok" : w.last_status === "never" || !w.last_status ? "neutral" : "danger"}>{w.last_status ?? "never"}</Badge>{w.last_attempt_at && <span className="ml-1 text-xs text-muted">{formatRelative(w.last_attempt_at)}</span>}</Td>
                  <Td><div className="flex gap-2"><Button size="sm" loading={busy === w.id} onClick={() => void test(w.id)}>Send test</Button><Button size="sm" variant="danger" disabled={busy === w.id} onClick={() => void remove(w.id)}>Delete</Button></div></Td>
                </Tr>
              ))}
            </TBody>
          </Table>
        )}
      </Async>
      <CreateWebhook open={adding} onClose={() => setAdding(false)} onCreated={() => void q.refetch()} />
    </Card>
  );
}

export function NotificationsPanel({ perms }: { perms: string[] }) {
  const q = useApiQuery((s) => extApi.prefs(s), []);
  return (
    <div className="space-y-4">
      <Card>
        <CardHeader title="Your notification preferences" description="Choose which events reach you and how. Applies to your account only." />
        <Async q={q} label="Preferences">{(p) => <Prefs initial={p} onSaved={() => void q.refetch()} />}</Async>
      </Card>
      {can(perms, "notifications:manage") ? <Webhooks /> : (
        <Card><CardHeader title="Webhooks" /><p className="text-sm text-muted">Managing webhooks needs the notifications:manage permission.</p></Card>
      )}
    </div>
  );
}
