"use client";
import { useState } from "react";
import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { Card, CardHeader } from "@/components/ui/Card";
import { Dialog } from "@/components/ui/Dialog";
import { EmptyState } from "@/components/ui/EmptyState";
import { Field, Input, Textarea } from "@/components/ui/Input";
import { LoadingState } from "@/components/ui/Skeleton";
import { Table, TBody, Td, Th, THead, Tr } from "@/components/ui/Table";
import { useToast } from "@/components/ui/Toast";
import { parseJsonObject, roboticsApi, toErr, useLoad, type AdapterOut, type DeviceOut, type Loaded } from "./api";
import { AvailabilityBadge, ErrBox, Select } from "./shared";

export function DevicesPanel({ devices, adapters, canManage, selected, onSelect }: {
  devices: Loaded<DeviceOut[]>; adapters: AdapterOut[]; canManage: boolean; selected: string | null; onSelect: (id: string) => void;
}) {
  const { toast } = useToast();
  const profiles = useLoad((sig) => roboticsApi.profiles(sig), "profiles").data;
  const [name, setName] = useState("");
  const [adapter, setAdapter] = useState("");
  const [profileId, setProfileId] = useState("");
  const [conn, setConn] = useState("");
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [del, setDel] = useState<DeviceOut | null>(null);
  const adapterName = adapter || adapters[0]?.name || "";
  const matching = (profiles ?? []).filter((p) => p.adapter === adapterName);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    const parsed = parseJsonObject(conn);
    if ("error" in parsed) { setErr(parsed.error); return; }
    setErr(null); setBusy(true);
    try {
      const d = await roboticsApi.createDevice({ name: name.trim(), adapter: adapterName, profile_id: profileId || null, connection: parsed.value });
      toast(d.simulated ? "Simulated device registered." : "Device registered.", "ok");
      setName(""); setConn(""); devices.reload(); onSelect(d.id);
    } catch (x) {
      const i = toErr(x);
      toast(i.status === 503 ? `Adapter unavailable: ${i.message}` : i.message, "error");
    } finally { setBusy(false); }
  }

  async function remove() {
    if (!del) return;
    setBusy(true);
    try { await roboticsApi.deleteDevice(del.id); toast("Device removed.", "ok"); setDel(null); devices.reload(); }
    catch (x) { toast(toErr(x).message, "error"); } finally { setBusy(false); }
  }

  return (
    <div className="space-y-6">
      <Card>
        <CardHeader title="Devices" description="Select a device to control it and see its command log." />
        {devices.loading ? <LoadingState label="Loading devices" /> : devices.error ? <ErrBox error={devices.error} onRetry={devices.reload} /> :
          !devices.data?.length ? <EmptyState title="No devices registered" description={canManage ? "Register a simulated device below to try the approval flow. No real hardware is connected." : "No devices yet. Registering needs robotics:manage."} /> : (
          <Table caption="Registered robot devices">
            <THead><Tr><Th>Name</Th><Th>Adapter</Th><Th>Mode</Th><Th>Actions</Th></Tr></THead>
            <TBody>
              {devices.data.map((d) => (
                <Tr key={d.id}>
                  <Td><span className="font-medium">{d.name}</span>{d.id === selected && <Badge tone="accent" className="ml-2">Selected</Badge>}</Td>
                  <Td className="font-mono text-xs">{d.adapter}</Td>
                  <Td><span className="flex flex-wrap gap-1"><AvailabilityBadge value={d.availability} />{d.simulated && <Badge tone="warm">Not a physical robot</Badge>}</span></Td>
                  <Td>
                    <span className="flex gap-2">
                      <Button size="sm" onClick={() => onSelect(d.id)} aria-pressed={d.id === selected} aria-label={`Control ${d.name}`}>Control</Button>
                      {canManage && <Button size="sm" variant="danger" onClick={() => setDel(d)} aria-label={`Remove ${d.name}`}>Remove</Button>}
                    </span>
                  </Td>
                </Tr>
              ))}
            </TBody>
          </Table>
        )}
      </Card>
      {canManage ? (
        <Card>
          <CardHeader title="Register device" description="Real adapters have no driver or hardware here, so registering one returns 503 unavailable." />
          <form onSubmit={submit} className="grid gap-4 md:grid-cols-2">
            <Field label="Name">{(f) => <Input {...f} required maxLength={120} value={name} onChange={(e) => setName(e.target.value)} />}</Field>
            <Select label="Adapter" value={adapterName} onChange={(v) => { setAdapter(v); setProfileId(""); }} disabled={!adapters.length} options={adapters.map((a) => [a.name, `${a.name} (${a.kind}, ${a.availability})`] as const)} />
            <Select label="Profile (limits)" value={profileId} onChange={setProfileId} options={[["", "No profile"], ...matching.map((p) => [p.id, p.name] as const)]} />
            <Field label="Connection (JSON object, no secrets)" hint="Simulated adapters need none." error={err}>{(f) => <Textarea {...f} className="font-mono" value={conn} onChange={(e) => setConn(e.target.value)} />}</Field>
            <div className="md:col-span-2"><Button type="submit" variant="primary" loading={busy} disabled={!name.trim() || !adapterName}>Register device</Button></div>
          </form>
        </Card>
      ) : <p className="text-sm text-muted">Registering or removing devices needs the robotics:manage permission.</p>}
      <Dialog open={!!del} onClose={() => setDel(null)} title="Remove device?" description={del ? `${del.name} will be removed from this workspace.` : undefined}
        footer={<><Button onClick={() => setDel(null)}>Cancel</Button><Button variant="danger" loading={busy} onClick={remove}>Remove</Button></>} />
    </div>
  );
}
