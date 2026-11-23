"use client";
import { useState } from "react";
import { Button } from "@/components/ui/Button";
import { Card, CardHeader } from "@/components/ui/Card";
import { EmptyState } from "@/components/ui/EmptyState";
import { Field, Input, Textarea } from "@/components/ui/Input";
import { LoadingState } from "@/components/ui/Skeleton";
import { Table, TBody, Td, Th, THead, Tr } from "@/components/ui/Table";
import { useToast } from "@/components/ui/Toast";
import { formatDateTime } from "@/lib/format";
import { parseJsonObject, roboticsApi, toErr, useLoad, type AdapterOut } from "./api";
import { ErrBox, Select } from "./shared";

export function ProfilesPanel({ canManage, adapters }: { canManage: boolean; adapters: AdapterOut[] }) {
  const p = useLoad((s) => roboticsApi.profiles(s), "profiles");
  const { toast } = useToast();
  const [name, setName] = useState("");
  const [adapter, setAdapter] = useState("");
  const [desc, setDesc] = useState("");
  const [limits, setLimits] = useState("");
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const adapterName = adapter || adapters[0]?.name || "";

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    const parsed = parseJsonObject(limits);
    if ("error" in parsed) { setErr(parsed.error); return; }
    setErr(null); setBusy(true);
    try {
      await roboticsApi.createProfile({ name: name.trim(), adapter: adapterName, limits: parsed.value, description: desc.trim() });
      toast("Profile created.", "ok");
      setName(""); setDesc(""); setLimits(""); p.reload();
    } catch (x) { toast(toErr(x).message, "error"); } finally { setBusy(false); }
  }

  return (
    <div className="space-y-6">
      <Card>
        <CardHeader title="Robot profiles" description="Limits (joint ranges, speed, workspace) are enforced by the server before any approval is requested." />
        {p.loading ? <LoadingState label="Loading profiles" /> : p.error ? <ErrBox error={p.error} onRetry={p.reload} /> :
          !p.data?.length ? <EmptyState title="No profiles yet" description={canManage ? "Create one below to attach limits to devices." : "Profiles will appear here once someone with robotics:manage creates them."} /> : (
          <Table caption="Robot profiles">
            <THead><Tr><Th>Name</Th><Th>Adapter</Th><Th>Limits</Th><Th>Created</Th></Tr></THead>
            <TBody>
              {p.data.map((x) => (
                <Tr key={x.id}>
                  <Td><div className="font-medium">{x.name}</div>{x.description && <div className="text-xs text-muted">{x.description}</div>}</Td>
                  <Td className="font-mono text-xs">{x.adapter}</Td>
                  <Td className="font-mono text-xs">{Object.keys(x.limits).length ? JSON.stringify(x.limits) : "none"}</Td>
                  <Td className="whitespace-nowrap text-xs text-muted">{formatDateTime(x.created_at)}</Td>
                </Tr>
              ))}
            </TBody>
          </Table>
        )}
      </Card>
      {canManage ? (
        <Card>
          <CardHeader title="New profile" />
          <form onSubmit={submit} className="grid gap-4 md:grid-cols-2">
            <Field label="Name">{(f) => <Input {...f} required maxLength={120} value={name} onChange={(e) => setName(e.target.value)} />}</Field>
            <Select label="Adapter" value={adapterName} onChange={setAdapter} disabled={!adapters.length} options={adapters.map((a) => [a.name, `${a.name} (${a.kind})`] as const)} />
            <Field label="Limits (JSON object)" hint='Example: {"max_speed": 0.5}' error={err}>{(f) => <Textarea {...f} className="font-mono" value={limits} onChange={(e) => setLimits(e.target.value)} />}</Field>
            <Field label="Description">{(f) => <Textarea {...f} maxLength={2000} value={desc} onChange={(e) => setDesc(e.target.value)} />}</Field>
            <div className="md:col-span-2"><Button type="submit" variant="primary" loading={busy} disabled={!name.trim() || !adapterName}>Create profile</Button></div>
          </form>
        </Card>
      ) : <p className="text-sm text-muted">Creating profiles needs the robotics:manage permission.</p>}
    </div>
  );
}
