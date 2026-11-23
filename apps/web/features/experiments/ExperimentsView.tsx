"use client";
import { useCallback, useEffect, useState } from "react";
import { Button, ErrorState, Skeleton, Tabs, useToast } from "@/components/ui";
import { DatasetsPanel } from "./DatasetsPanel";
import { ExperimentDetail } from "./ExperimentDetail";
import { ExperimentForm } from "./ExperimentForm";
import { ProgressPanel } from "./ProgressPanel";
import { RegistryPanel } from "./RegistryPanel";
import { expApi, toErrorInfo, type ErrorInfo } from "./api";

export function ExperimentsView() {
  const { toast } = useToast();
  const [perms, setPerms] = useState<string[] | null>(null);
  const [permError, setPermError] = useState<ErrorInfo | null>(null);
  const [tab, setTab] = useState("registry");
  const [version, setVersion] = useState(0);
  const [creating, setCreating] = useState(false);
  const [openId, setOpenId] = useState<string | null>(null);

  useEffect(() => {
    expApi.me().then((m) => setPerms(m.permissions), (e) => setPermError(toErrorInfo(e)));
  }, []);
  const changed = useCallback(() => setVersion((v) => v + 1), []);

  const has = (p: string) => perms !== null && (perms.includes("*") || perms.includes(p));
  if (permError) return <div className="mx-auto max-w-5xl px-4 py-6 sm:px-6"><ErrorState title="Could not load your permissions" message={permError.message} requestId={permError.requestId} /></div>;
  if (perms !== null && !has("experiments:read")) return <div className="mx-auto max-w-5xl px-4 py-6 sm:px-6"><ErrorState title="No access to experiments" message="Your role does not include experiments:read. Ask a workspace owner for access." /></div>;
  const canWrite = has("experiments:write");
  const canRun = has("experiments:run");

  return (
    <div className="mx-auto max-w-5xl space-y-6 px-4 py-6 sm:px-6">
      <header className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight">Experiment Studio</h1>
          <p className="mt-1 max-w-xl text-sm text-muted">Design experiments, run them, and keep immutable, reproducible records. Results are shown only when an executor has produced them; simulated runs are labelled.</p>
        </div>
        {canWrite && <Button variant="primary" onClick={() => setCreating(true)}>New experiment</Button>}
      </header>

      {perms === null ? <Skeleton className="h-60 w-full" /> : openId ? (
        <ExperimentDetail id={openId} canWrite={canWrite} canRun={canRun} onBack={() => setOpenId(null)} onChanged={changed} />
      ) : (
        <>
          <ProgressPanel version={version} onOpen={setOpenId} />
          <Tabs label="Experiment views" value={tab} onChange={setTab} items={[
            { id: "registry", label: "Registry", content: <RegistryPanel version={version} onOpen={setOpenId} canWrite={canWrite} onCreate={() => setCreating(true)} /> },
            { id: "datasets", label: "Datasets", content: <DatasetsPanel canWrite={canWrite} /> },
          ]} />
        </>
      )}
      {canWrite && <ExperimentForm open={creating} onClose={() => setCreating(false)} onSaved={(x) => { setCreating(false); toast("Experiment registered as draft", "ok"); changed(); setOpenId(x.id); }} />}
    </div>
  );
}
