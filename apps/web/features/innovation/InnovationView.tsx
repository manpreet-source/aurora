"use client";

import { useEffect, useState } from "react";
import { Badge, Button, EmptyState, Field, Input, LoadingState, Textarea, Dialog, useToast } from "@/components/ui";
import { useCursorList } from "@/lib/api/hooks";
import { formatRelative } from "@/lib/format";
import { innovationApi, toErrorInfo, type ErrorInfo, type IdeaOut } from "./api";
import { IdeaDetail } from "./IdeaDetail";
import { ErrorBox, StageBadge } from "./parts";
import { BOARD_STAGES, CLOSED_STAGES, STAGE, groupByStage, has } from "./util";

export function InnovationView() {
  const [me, setMe] = useState<{ id: string; perms: string[] } | null>(null);
  const [meError, setMeError] = useState<ErrorInfo | null>(null);
  const [q, setQ] = useState("");
  const [query, setQuery] = useState("");
  const [selected, setSelected] = useState<IdeaOut | null>(null);
  const [creating, setCreating] = useState(false);

  useEffect(() => {
    innovationApi.me().then((m) => setMe({ id: m.user.id, perms: m.permissions }), (e) => setMeError(toErrorInfo(e)));
  }, []);
  useEffect(() => {
    const t = setTimeout(() => setQuery(q), 300);
    return () => clearTimeout(t);
  }, [q]);

  const canRead = me ? has(me.perms, "innovation:read") : true;
  const list = useCursorList((c, s) => innovationApi.ideas(query, c, s), (i) => i.id, ["ideas", query], { enabled: canRead && me !== null });

  function updated(idea: IdeaOut): void {
    setSelected(idea);
    void list.reload();
  }

  return (
    <div className="space-y-6">
      <header className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight">Innovation Lab</h1>
          <p className="mt-1 max-w-3xl text-sm text-muted">
            Track an idea from capture to a human decision. Code only runs in the sandbox, never on the host. Approval records that a person signed off; it deploys nothing.
            Sandbox isolation is best effort and is reported honestly on every run.
          </p>
        </div>
        {me && has(me.perms, "innovation:write") && !selected && <Button variant="primary" onClick={() => setCreating(true)}>New idea</Button>}
      </header>

      {meError && <ErrorBox error={meError} title="Could not load your permissions" />}
      {me && !canRead ? (
        <EmptyState title="Innovation is not available to your role" description="Your account does not include innovation:read." />
      ) : selected && me ? (
        <IdeaDetail key={selected.id} idea={selected} me={me} onUpdated={updated} onBack={() => setSelected(null)} />
      ) : (
        <>
          <div className="max-w-md">
            <Field label="Search ideas">{(p) => <Input type="search" value={q} onChange={(e) => setQ(e.target.value)} placeholder="Title or description" {...p} />}</Field>
          </div>
          {me === null || list.loading ? (
            <LoadingState label="Loading ideas" lines={5} />
          ) : list.error ? (
            <ErrorBox error={list.error} title="Could not load ideas" onRetry={() => void list.reload()} />
          ) : list.items.length === 0 ? (
            <EmptyState
              title={query ? "No ideas match this search" : "No ideas yet"}
              description={query ? "Try different words." : "Capture the first idea to start the lifecycle. Nothing is generated for you."}
              action={!query && has(me.perms, "innovation:write") ? <Button variant="primary" onClick={() => setCreating(true)}>New idea</Button> : undefined}
            />
          ) : (
            <Board ideas={list.items} onOpen={setSelected} />
          )}
          {list.hasMore && (
            <div className="flex items-center gap-3">
              <span className="text-xs text-muted">{list.items.length} ideas loaded; more exist.</span>
              <Button size="sm" loading={list.loadingMore} onClick={() => void list.loadMore()}>Load more</Button>
            </div>
          )}
        </>
      )}
      <CreateIdea open={creating} onClose={() => setCreating(false)} onCreated={(i) => { setCreating(false); void list.reload(); setSelected(i); }} />
    </div>
  );
}

function Board({ ideas, onOpen }: { ideas: IdeaOut[]; onOpen: (i: IdeaOut) => void }) {
  const g = groupByStage(ideas);
  const closed = CLOSED_STAGES.flatMap((s) => g[s]);
  return (
    <div className="space-y-4">
      <div role="region" aria-label="Lifecycle board" tabIndex={0} className="overflow-x-auto rounded-(--radius-card) pb-2">
        <ol className="flex min-w-max gap-3">
          {BOARD_STAGES.map((s) => (
            <li key={s} className="w-60 shrink-0 rounded-(--radius-card) border border-line bg-surface/40 p-3">
              <div className="mb-3 flex items-center justify-between gap-2">
                <h2 className="text-xs font-semibold tracking-wide text-text">{STAGE[s].label}</h2>
                <span className="text-xs tabular-nums text-muted" aria-label={`${g[s].length} ideas`}>{g[s].length}</span>
              </div>
              <p className="mb-3 text-[11px] leading-4 text-muted">{STAGE[s].note}</p>
              <ul className="space-y-2">
                {g[s].map((i) => <IdeaCard key={i.id} idea={i} onOpen={onOpen} />)}
              </ul>
            </li>
          ))}
        </ol>
      </div>
      {closed.length > 0 && (
        <section aria-label="Closed ideas">
          <h2 className="mb-2 text-xs font-semibold text-muted">Closed ({closed.length})</h2>
          <ul className="grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
            {closed.map((i) => <IdeaCard key={i.id} idea={i} onOpen={onOpen} showStage />)}
          </ul>
        </section>
      )}
    </div>
  );
}

function IdeaCard({ idea, onOpen, showStage }: { idea: IdeaOut; onOpen: (i: IdeaOut) => void; showStage?: boolean }) {
  return (
    <li>
      <button
        type="button"
        onClick={() => onOpen(idea)}
        className="w-full rounded-lg border border-line bg-bg-2 p-3 text-left transition-colors hover:border-accent/40 hover:bg-white/4"
      >
        <span className="block text-sm font-medium text-text">{idea.title}</span>
        <span className="mt-1 flex flex-wrap items-center gap-1.5 text-[11px] text-muted">
          {showStage && <StageBadge stage={idea.stage} />}
          {idea.domain && <span>{idea.domain}</span>}
          <span className="tabular-nums">{idea.artifact_count} artifacts</span>
          <span className="tabular-nums">{idea.sandbox_run_ids.length} runs</span>
          <span>updated {formatRelative(idea.updated_at)}</span>
        </span>
        <span className="mt-2 flex flex-wrap gap-1.5">
          {idea.generated_by_agent && <Badge tone="warm" title="Proposed by an agent; not a verified idea">Machine-proposed</Badge>}
          {idea.last_test_passed === true && <Badge tone="ok">Last test passed</Badge>}
          {idea.last_test_passed === false && <Badge tone="danger">Last test failed</Badge>}
        </span>
      </button>
    </li>
  );
}

function CreateIdea({ open, onClose, onCreated }: { open: boolean; onClose: () => void; onCreated: (i: IdeaOut) => void }) {
  const { toast } = useToast();
  const [title, setTitle] = useState("");
  const [description, setDescription] = useState("");
  const [domain, setDomain] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function submit(): Promise<void> {
    if (!title.trim() || !description.trim()) {
      setError("Title and description are required.");
      return;
    }
    setBusy(true);
    setError(null);
    try {
      const i = await innovationApi.create({ title: title.trim(), description: description.trim(), domain: domain.trim() });
      toast("Idea created", "ok");
      setTitle(""); setDescription(""); setDomain("");
      onCreated(i);
    } catch (e) {
      const info = toErrorInfo(e);
      setError(info.requestId ? `${info.message} (request id ${info.requestId})` : info.message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <Dialog
      open={open}
      onClose={onClose}
      title="New idea"
      description="Written by you. It starts at the Idea stage with no assessment."
      footer={<><Button onClick={onClose}>Cancel</Button><Button variant="primary" loading={busy} onClick={() => void submit()}>Create idea</Button></>}
    >
      <form className="space-y-3" onSubmit={(e) => { e.preventDefault(); void submit(); }}>
        <Field label="Title">{(p) => <Input value={title} maxLength={200} onChange={(e) => setTitle(e.target.value)} {...p} />}</Field>
        <Field label="Description">{(p) => <Textarea value={description} maxLength={8000} onChange={(e) => setDescription(e.target.value)} {...p} />}</Field>
        <Field label="Domain (optional)">{(p) => <Input value={domain} maxLength={120} onChange={(e) => setDomain(e.target.value)} {...p} />}</Field>
        {error && <p role="alert" className="text-sm text-danger">{error}</p>}
      </form>
    </Dialog>
  );
}
