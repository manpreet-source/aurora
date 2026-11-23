"use client";

import { useEffect, useState, type FormEvent } from "react";
import { api } from "@/lib/api";
import { useAction, useQuery } from "@/lib/hooks";
import { useCan } from "@/components/session";
import { Badge, btnPrimary, Card, Denied, ErrorNote, Field, inputCls, Loading, PageHeader } from "@/components/ui";
import type { TenantSettings } from "@aurora/api";

export function SettingsView() {
  const can = useCan("settings:read");
  const canManage = useCan("settings:manage");
  const canSystem = useCan("system:read");
  const settings = useQuery((s) => api.system.settings(s), [], can);
  const version = useQuery((s) => api.system.version(s), [], canSystem);
  const modules = useQuery((s) => api.system.modules(s), [], canSystem);
  if (!can) return <><PageHeader title="System settings" intro="Tenant-wide defaults." /><Denied need="settings:read" /></>;
  return (
    <>
      <PageHeader title="System settings" intro="Tenant-wide defaults. Changes are audited. Security policy is never loosened from here." />
      <div className="space-y-6">
        <ErrorNote message={settings.error} onRetry={settings.reload} />
        {settings.loading && !settings.data ? <Loading label="Loading settings" /> : null}
        {settings.data ? <SettingsForm initial={settings.data} canManage={canManage} onSaved={settings.reload} /> : null}
        {canSystem ? (
          <>
            <Card title="Build">
              <ErrorNote message={version.error} onRetry={version.reload} />
              {version.data ? (
                <dl className="grid gap-4 text-sm sm:grid-cols-4">
                  <div><dt className="text-muted">Version</dt><dd>{version.data.version}</dd></div>
                  <div><dt className="text-muted">Environment</dt><dd>{version.data.environment}</dd></div>
                  <div><dt className="text-muted">Python</dt><dd>{version.data.python}</dd></div>
                  <div><dt className="text-muted">Commit</dt><dd className="font-mono text-xs">{version.data.commit ?? "not recorded"}</dd></div>
                </dl>
              ) : version.loading ? <Loading /> : null}
            </Card>
            <Card title="Module registry">
              <ErrorNote message={modules.error} onRetry={modules.reload} />
              {modules.loading && !modules.data ? <Loading label="Loading modules" /> : null}
              {modules.data ? (
                <div className="relative overflow-x-auto">
                  <table className="w-full min-w-[36rem] text-left text-sm">
                    <caption className="sr-only">Backend modules with maturity and runtime status</caption>
                    <thead className="text-xs uppercase tracking-wide text-muted"><tr><th scope="col" className="py-2 pr-3">Module</th><th scope="col" className="py-2 pr-3">Phase</th><th scope="col" className="py-2 pr-3">Maturity</th><th scope="col" className="py-2 pr-3">Status</th><th scope="col" className="py-2">Detail</th></tr></thead>
                    <tbody>
                      {modules.data.map((m) => (
                        <tr key={m.name} className="border-t border-line align-top">
                          <td className="py-2 pr-3">{m.label}<span className="block font-mono text-xs text-muted">{m.name}</span></td>
                          <td className="py-2 pr-3">{m.phase}</td>
                          <td className="py-2 pr-3"><Badge tone={m.maturity === "implemented" ? "ok" : m.maturity === "planned" ? "neutral" : "warn"}>{m.maturity}</Badge></td>
                          <td className="py-2 pr-3">{String(m.status)}</td>
                          <td className="py-2 text-muted">{m.detail}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              ) : null}
            </Card>
          </>
        ) : null}
      </div>
    </>
  );
}

function SettingsForm({ initial, canManage, onSaved }: { initial: TenantSettings; canManage: boolean; onSaved: () => void }) {
  const [temp, setTemp] = useState(String(initial.chat_temperature));
  const [tokens, setTokens] = useState(String(initial.chat_max_tokens));
  const [ret, setRet] = useState(initial.memory_default_retention_days === null ? "" : String(initial.memory_default_retention_days));
  const [approval, setApproval] = useState(initial.require_approval_for_high_risk);
  const [cloud, setCloud] = useState(initial.allow_cloud_compute);
  const act = useAction();
  const [saved, setSaved] = useState(false);
  useEffect(() => {
    setTemp(String(initial.chat_temperature));
    setTokens(String(initial.chat_max_tokens));
    setRet(initial.memory_default_retention_days === null ? "" : String(initial.memory_default_retention_days));
    setApproval(initial.require_approval_for_high_risk);
    setCloud(initial.allow_cloud_compute);
  }, [initial]);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setSaved(false);
    const ok = await act.run(() =>
      api.system.updateSettings({
        chat_temperature: Number(temp),
        chat_max_tokens: Number(tokens),
        memory_default_retention_days: ret.trim() === "" ? null : Number(ret),
        require_approval_for_high_risk: approval,
        allow_cloud_compute: cloud,
      }),
    );
    if (ok) { setSaved(true); onSaved(); }
  }
  return (
    <Card title="Tenant defaults">
      <form onSubmit={submit} className="space-y-4">
        <fieldset disabled={!canManage || act.busy} className="grid gap-4 sm:grid-cols-2">
          <Field label="Chat temperature" hint="0 to 2.">{(id) => <input id={id} type="number" step="0.05" min={0} max={2} value={temp} onChange={(e) => setTemp(e.target.value)} className={inputCls} />}</Field>
          <Field label="Chat max tokens">{(id) => <input id={id} type="number" min={1} step={1} value={tokens} onChange={(e) => setTokens(e.target.value)} className={inputCls} />}</Field>
          <Field label="Memory retention (days)" hint="Leave empty to keep memory until deleted.">{(id) => <input id={id} type="number" min={1} step={1} value={ret} onChange={(e) => setRet(e.target.value)} className={inputCls} />}</Field>
          <Field label="Audit retention (days)" hint="Read-only: managed by the platform.">{(id) => <input id={id} value={initial.audit_retention_days} readOnly className={inputCls} />}</Field>
          <label className="flex items-start gap-2 text-sm sm:col-span-2"><input type="checkbox" checked={approval} onChange={(e) => setApproval(e.target.checked)} className="mt-0.5 size-6 accent-[var(--color-accent)]" />Require approval for high-risk actions</label>
          <label className="flex items-start gap-2 text-sm sm:col-span-2"><input type="checkbox" checked={cloud} onChange={(e) => setCloud(e.target.checked)} className="mt-0.5 size-6 accent-[var(--color-accent)]" /><span>Allow cloud compute<span className="block text-xs text-muted">Only a permission flag. No cloud executor exists in this build, and confidential data never leaves local compute.</span></span></label>
        </fieldset>
        <ErrorNote message={act.error} />
        {saved ? <p role="status" className="text-sm text-ok">Settings saved.</p> : null}
        {canManage ? <button type="submit" className={btnPrimary} disabled={act.busy}>{act.busy ? "Saving…" : "Save settings"}</button> : <p className="text-xs text-muted">Editing requires settings:manage.</p>}
      </form>
    </Card>
  );
}
