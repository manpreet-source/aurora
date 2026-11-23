"use client";
import { useEffect, useId, useState } from "react";
import { Button, Dialog, Field, Input, Textarea } from "@/components/ui";
import { expApi, toErrorInfo } from "./api";
import { Select } from "./shared";
import type { ExperimentOut } from "./types";
import { EXECUTORS, parseConfig, splitList } from "./util";
import { useLoad } from "./use-load";

/** Design form. With `existing` it edits a draft (PATCH); otherwise it registers a new experiment (POST). */
export function ExperimentForm({ open, existing, onClose, onSaved }: { open: boolean; existing?: ExperimentOut; onClose: () => void; onSaved: (x: ExperimentOut) => void }) {
  const formId = useId();
  const [title, setTitle] = useState("");
  const [question, setQuestion] = useState("");
  const [hypothesis, setHypothesis] = useState("");
  const [baseline, setBaseline] = useState("");
  const [refs, setRefs] = useState("");
  const [metrics, setMetrics] = useState("");
  const [executor, setExecutor] = useState("manual");
  const [config, setConfig] = useState("");
  const [datasetId, setDatasetId] = useState("");
  const [versionId, setVersionId] = useState("");
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [serverError, setServerError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    if (!open) return;
    setTitle(existing?.title ?? "");
    setQuestion(existing?.question ?? "");
    setHypothesis(existing?.hypothesis ?? "");
    setBaseline(existing?.baseline ?? "");
    setRefs(existing?.references.join("\n") ?? "");
    setMetrics(existing?.metrics.join(", ") ?? "");
    setExecutor(existing?.executor ?? "manual");
    setConfig(existing && Object.keys(existing.config).length ? JSON.stringify(existing.config, null, 2) : "");
    setDatasetId("");
    setVersionId("");
    setErrors({});
    setServerError(null);
  }, [open, existing]);

  const datasets = useLoad((s) => (open && !existing ? expApi.datasets(s) : Promise.resolve([])), [open, !!existing]);
  const versions = useLoad((s) => (datasetId ? expApi.versions(datasetId, s) : Promise.resolve([])), [datasetId]);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    const errs: Record<string, string> = {};
    if (!title.trim()) errs.title = "Give the experiment a title.";
    if (!question.trim()) errs.question = "State the question being tested.";
    if (!hypothesis.trim()) errs.hypothesis = "State a hypothesis that a result could contradict.";
    const cfg = parseConfig(config);
    if (!cfg.ok) errs.config = cfg.error;
    setErrors(errs);
    if (Object.keys(errs).length || !cfg.ok) return;
    setSaving(true);
    setServerError(null);
    const base = {
      title: title.trim(), question: question.trim(), hypothesis: hypothesis.trim(), baseline: baseline.trim(),
      references: splitList(refs), metrics: splitList(metrics), config: cfg.value,
    };
    try {
      const saved = existing
        ? await expApi.update(existing.id, base)
        : await expApi.create({ ...base, executor: executor.trim() || "manual", dataset_version_id: versionId || null });
      onSaved(saved);
    } catch (err) {
      const i = toErrorInfo(err);
      setServerError(i.status === 409 ? `${i.message} Completed experiments are immutable; register a new experiment instead.` : `${i.message}${i.requestId ? ` (request id ${i.requestId})` : ""}`);
    } finally {
      setSaving(false);
    }
  }

  return (
    <Dialog
      open={open}
      onClose={onClose}
      title={existing ? "Edit draft experiment" : "New experiment"}
      description={existing ? "Only drafts can be edited. Completed experiments are immutable." : "Define what is tested before any run exists. Results will only come from executed runs."}
      footer={<><Button onClick={onClose}>Cancel</Button><Button variant="primary" type="submit" form={formId} loading={saving}>{existing ? "Save changes" : "Register experiment"}</Button></>}
    >
      <form id={formId} onSubmit={(e) => void submit(e)} noValidate className="max-h-[60vh] space-y-4 overflow-y-auto pr-1">
        {serverError && <p role="alert" className="rounded-lg border border-danger/30 bg-danger/5 p-3 text-sm text-danger">{serverError}</p>}
        <Field label="Title" error={errors.title}>{(p) => <Input {...p} maxLength={200} value={title} onChange={(e) => setTitle(e.target.value)} />}</Field>
        <Field label="Question" error={errors.question}>{(p) => <Textarea {...p} maxLength={2000} value={question} onChange={(e) => setQuestion(e.target.value)} />}</Field>
        <Field label="Hypothesis" error={errors.hypothesis}>{(p) => <Textarea {...p} maxLength={2000} value={hypothesis} onChange={(e) => setHypothesis(e.target.value)} />}</Field>
        <Field label="Baseline" hint="What the result is compared against (optional).">{(p) => <Textarea {...p} className="min-h-16" maxLength={2000} value={baseline} onChange={(e) => setBaseline(e.target.value)} />}</Field>
        <Field label="References" hint="Paper ids, DOIs or URLs, one per line.">{(p) => <Textarea {...p} className="min-h-16" value={refs} onChange={(e) => setRefs(e.target.value)} />}</Field>
        <Field label="Metrics" hint="Comma separated names the executor will report.">{(p) => <Input {...p} value={metrics} onChange={(e) => setMetrics(e.target.value)} />}</Field>
        {!existing && (
          <>
            <Field label="Executor" hint="manual records nothing by itself; other executors produce measured results.">
              {(p) => (
                <>
                  <Input {...p} list={`${formId}-ex`} value={executor} onChange={(e) => setExecutor(e.target.value)} />
                  <datalist id={`${formId}-ex`}>{EXECUTORS.map((x) => <option key={x} value={x} />)}</datalist>
                </>
              )}
            </Field>
            <Field label="Dataset" hint={datasets.error ? `Datasets unavailable: ${datasets.error.message}` : "Optional. Pin an immutable dataset version for reproducibility."}>
              {(p) => (
                <Select {...p} value={datasetId} onChange={(e) => { setDatasetId(e.target.value); setVersionId(""); }}>
                  <option value="">No dataset</option>
                  {(datasets.data ?? []).map((d) => <option key={d.id} value={d.id}>{d.name}</option>)}
                </Select>
              )}
            </Field>
            {datasetId && (
              <Field label="Dataset version" hint={versions.data && versions.data.length === 0 ? "This dataset has no versions yet; add one in the Datasets tab." : undefined}>
                {(p) => (
                  <Select {...p} value={versionId} onChange={(e) => setVersionId(e.target.value)}>
                    <option value="">Choose a version</option>
                    {(versions.data ?? []).map((v) => <option key={v.id} value={v.id}>v{v.version}{v.row_count != null ? ` (${v.row_count} rows)` : ""}</option>)}
                  </Select>
                )}
              </Field>
            )}
          </>
        )}
        <Field label="Config (JSON object)" error={errors.config} hint="Parameters passed to the executor, e.g. {&quot;steps&quot;: 100}.">
          {(p) => <Textarea {...p} className="min-h-28 font-mono text-xs" spellCheck={false} value={config} onChange={(e) => setConfig(e.target.value)} />}
        </Field>
      </form>
    </Dialog>
  );
}
