"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import { useSearchParams } from "next/navigation";
import { Badge, Button, Dialog, EmptyState, ErrorState, Input, LoadingState, useToast } from "@/components/ui";
import { cn } from "@/lib/cn";
import type { ConversationOut, ModelOut, TaskKindOut, TaskOut, UploadOut } from "@/lib/api/types";
import type { RosterEntry, SourceHealth } from "./agent-types";
import { AgentTurnView } from "./AgentTurnView";
import { PendingApprovals } from "./ApprovalCard";
import { chatApi, downloadBlob, errorInfo, ApiError } from "./api";
import { buildPrintHtml, printThread } from "./pdf";
import { useAgentTurns } from "./useAgentTurns";
import { Composer } from "./Composer";
import { ConversationList } from "./ConversationList";
import { MessageList } from "./MessageList";
import { TaskPanel } from "./TaskPanel";
import { useChat } from "./useChat";

function setUrl(id: string | null) {
  try {
    window.history.replaceState(null, "", id ? `/chat?c=${encodeURIComponent(id)}` : "/chat");
  } catch {
    /* URL sync is best-effort */
  }
}

export function ChatView() {
  const { toast } = useToast();
  const params = useSearchParams();
  const [activeId, setActiveId] = useState<string | null>(params.get("c"));
  const [refreshKey, setRefreshKey] = useState(0);
  const [listOpen, setListOpen] = useState(false);
  const [conv, setConv] = useState<ConversationOut | null>(null);
  const [models, setModels] = useState<ModelOut[] | null>(null);
  const [modelsNote, setModelsNote] = useState<string | null>(null);
  const [modelId, setModelId] = useState<string | null>(null);
  const [attachments, setAttachments] = useState<UploadOut[]>([]);
  const [uploading, setUploading] = useState(false);
  const [uploadError, setUploadError] = useState<string | null>(null);
  const [kinds, setKinds] = useState<TaskKindOut[] | null>(null);
  const [task, setTask] = useState<TaskOut | null>(null);
  const [renaming, setRenaming] = useState(false);
  const [title, setTitle] = useState("");
  const [deleting, setDeleting] = useState(false);

  const [roster, setRoster] = useState<RosterEntry[] | null>(null);
  const [rosterNote, setRosterNote] = useState<string | null>(null);
  const [agentKey, setAgentKey] = useState<string | null>(null);
  const [research, setResearch] = useState(false);
  const [sources, setSources] = useState<SourceHealth[] | null>(null);
  const [approvalKey, setApprovalKey] = useState(0);
  const agents = useAgentTurns();

  const bump = useCallback(() => setRefreshKey((n) => n + 1), []);
  const resetAgents = agents.reset;
  const select = useCallback((id: string | null) => {
    setActiveId(id);
    setUrl(id);
    setListOpen(false);
    setAttachments([]);
    setTask(null);
    resetAgents();
  }, [resetAgents]);
  const onCreated = useCallback((id: string) => {
    setActiveId(id);
    setUrl(id);
  }, []);

  const chat = useChat(activeId, onCreated, bump);

  // Models: discovered from providers, never hardcoded. 403 (no models:read) falls back to routing policy.
  useEffect(() => {
    chatApi
      .models()
      .then((m) => setModels(m.filter((x) => x.capabilities.includes("chat") || x.capabilities.length === 0)))
      .catch((e) => {
        setModels([]);
        setModelsNote(e instanceof ApiError && e.status === 403 ? "Model list not permitted; routing decides." : `Models unavailable: ${errorInfo(e).message}`);
      });
    chatApi.taskKinds().then(setKinds).catch(() => setKinds([]));
    chatApi
      .roster()
      .then(setRoster)
      .catch((e) => {
        setRoster([]);
        setRosterNote(e instanceof ApiError && e.status === 403 ? "Agents not permitted for your role." : `Agents unavailable: ${errorInfo(e).message}`);
      });
    chatApi.researchSources().then(setSources).catch(() => setSources([]));
  }, []);

  // Header metadata for the active conversation.
  useEffect(() => {
    if (!activeId) {
      setConv(null);
      return;
    }
    let cancelled = false;
    chatApi
      .getConversation(activeId)
      .then((c) => {
        if (cancelled) return;
        setConv(c);
        setModelId((cur) => (c.model_id ? c.model_id : cur));
      })
      .catch(() => !cancelled && setConv(null));
    return () => {
      cancelled = true;
    };
  }, [activeId, refreshKey]);

  const sendable = attachments.filter((a) => a.scan_verdict === "clean");

  const researcher = roster?.find((a) => a.key === "researcher") ?? null;
  const researchBlocked = roster === null ? "Loading agents…" : !researcher ? "The researcher agent is not in the roster." : !researcher.seeded || !researcher.enabled ? "The researcher agent is not seeded or enabled." : null;
  const reachable = (sources ?? []).filter((s) => s.availability === "available" || s.availability === "unverified");
  const sourcesNote =
    sources === null ? null : sources.length === 0 ? "Research source status unavailable." : reachable.length === 0 ? "No research source is currently available; results may be empty." : `Sources: ${sources.map((s) => `${s.source} ${s.availability}`).join(", ")}${sources.some((s) => !s.live_verified) ? " (live access not verified)" : ""}.`;

  const runAgent = (key: string, text: string, isResearch: boolean) => {
    const a = roster?.find((x) => x.key === key);
    void agents.run(key, a?.name ?? key, text, isResearch, modelId);
    setAttachments([]);
  };

  const onSend = (text: string): boolean => {
    const key = research ? "researcher" : agentKey;
    if (key) {
      if (research && researchBlocked) return false;
      runAgent(key, text, research);
      return true;
    }
    chat.send({ message: text, modelId, attachments: sendable.map((a) => a.id) });
    setAttachments([]);
    return true;
  };

  const onFiles = async (files: File[]) => {
    setUploading(true);
    setUploadError(null);
    for (const f of files) {
      try {
        const u = await chatApi.upload(f);
        setAttachments((xs) => [...xs, u]);
      } catch (e) {
        const i = errorInfo(e);
        setUploadError(`${f.name}: ${i.message}${i.requestId ? ` (request ${i.requestId})` : ""}`);
      }
    }
    setUploading(false);
  };

  const removeAttachment = (id: string) => {
    setAttachments((xs) => xs.filter((a) => a.id !== id));
    chatApi.deleteUpload(id).catch((e) => toast(`Could not delete the upload: ${errorInfo(e).message}`, "error"));
  };

  const llmKind = kinds?.find((k) => k.kind === "llm.complete") ?? null;
  const taskInput = useMemo(() => {
    const props = (llmKind?.input_schema?.["properties"] ?? {}) as Record<string, unknown>;
    return (text: string): Record<string, unknown> | null =>
      "prompt" in props ? { prompt: text } : "messages" in props ? { messages: [{ role: "user", content: text }] } : null;
  }, [llmKind]);

  const runTask = (text: string): boolean => {
    const input = taskInput(text);
    if (!input) {
      toast("The llm.complete task schema is not understood by this page; cannot submit.", "error");
      return false;
    }
    chatApi
      .submitTask({ kind: "llm.complete", title: text.slice(0, 80), input })
      .then(setTask)
      .catch((e) => toast(`Task submit failed: ${errorInfo(e).message}`, "error"));
    return true;
  };

  const patch = async (b: Parameters<typeof chatApi.updateConversation>[1], okMsg: string) => {
    if (!conv) return;
    try {
      setConv(await chatApi.updateConversation(conv.id, b));
      bump();
      toast(okMsg, "ok");
    } catch (e) {
      toast(errorInfo(e).message, "error");
    }
  };

  const doExport = async (format: "json" | "markdown") => {
    if (!conv) return;
    try {
      const { blob, filename } = await chatApi.exportConversation(conv.id, format);
      downloadBlob(blob, filename);
    } catch (e) {
      toast(`Export failed: ${errorInfo(e).message}`, "error");
    }
  };

  const doDelete = async () => {
    if (!conv) return;
    try {
      await chatApi.deleteConversation(conv.id);
      setDeleting(false);
      select(null);
      bump();
      toast("Conversation deleted", "ok");
    } catch (e) {
      toast(errorInfo(e).message, "error");
    }
  };

  const onFeedback = async (id: string, rating: "up" | "down") => {
    const prev = chat.messages.find((m) => m.id === id)?.feedback ?? null;
    chat.setFeedback(id, rating);
    try {
      await chatApi.feedback(id, { rating });
    } catch (e) {
      chat.setFeedback(id, prev);
      toast(`Feedback not saved: ${errorInfo(e).message}`, "error");
    }
  };

  const idle = !activeId && chat.messages.length === 0 && agents.turns.length === 0;
  const lastTurn = agents.turns[agents.turns.length - 1];
  const trailing = agents.turns.map((t) => (
    <AgentTurnView
      key={t.id}
      t={t}
      onApprovalChange={() => setApprovalKey((n) => n + 1)}
      onRetry={() => runAgent(t.agentKey, t.input, t.research)}
    />
  ));
  const doPdf = () => {
    if (!printThread(buildPrintHtml(conv?.title || "Aurora conversation", chat.messages, agents.turns))) toast("Could not open the print view in this browser.", "error");
  };

  return (
    <div className="flex h-[calc(100dvh-4rem)] min-h-96 overflow-hidden">
      <aside
        className={cn(
          "z-10 w-72 shrink-0 border-r border-line bg-bg-2 max-lg:absolute max-lg:inset-y-0 max-lg:left-0 max-lg:shadow-2xl",
          listOpen ? "max-lg:block" : "max-lg:hidden",
        )}
      >
        <ConversationList activeId={activeId} refreshKey={refreshKey} onSelect={select} onNew={() => select(null)} />
      </aside>

      <section className="flex min-w-0 flex-1 flex-col" aria-label="Chat">
        <header className="flex flex-wrap items-center gap-2 border-b border-line px-3 py-2 sm:px-4">
          <Button size="sm" variant="ghost" className="lg:hidden" aria-expanded={listOpen} onClick={() => setListOpen((v) => !v)}>
            Conversations
          </Button>
          <h1 className="min-w-0 flex-1 truncate text-sm font-semibold">{conv?.title || (activeId ? "Conversation" : "New conversation")}</h1>
          {chat.meta && <Badge tone={chat.meta.simulated ? "warm" : "accent"}>{chat.meta.label ?? chat.meta.model_name}</Badge>}
          {(conv || agents.turns.length > 0) && (
            <Button size="sm" variant="ghost" onClick={doPdf} title="Opens the print dialog; choose Save as PDF">Export PDF</Button>
          )}
          {conv && (
            <>
              <Button size="sm" variant="ghost" onClick={() => { setTitle(conv.title); setRenaming(true); }}>Rename</Button>
              <Button size="sm" variant="ghost" aria-pressed={conv.pinned} onClick={() => patch({ pinned: !conv.pinned }, conv.pinned ? "Unpinned" : "Pinned")}>
                {conv.pinned ? "Unpin" : "Pin"}
              </Button>
              <Button size="sm" variant="ghost" onClick={() => patch({ archived: !conv.archived }, conv.archived ? "Restored" : "Archived")}>
                {conv.archived ? "Unarchive" : "Archive"}
              </Button>
              <Button size="sm" variant="ghost" onClick={() => doExport("markdown")}>Export .md</Button>
              <Button size="sm" variant="ghost" onClick={() => doExport("json")}>Export .json</Button>
              <Button size="sm" variant="ghost" onClick={() => setDeleting(true)}>Delete</Button>
            </>
          )}
        </header>

        {chat.loading ? (
          <LoadingState label="Loading messages" lines={6} className="p-6" />
        ) : chat.loadError ? (
          <div className="p-6">
            <ErrorState title="Could not load this conversation" message={chat.loadError.message} requestId={chat.loadError.requestId} onRetry={activeId ? () => void chat.reload(activeId) : undefined} />
          </div>
        ) : idle ? (
          <div className="grid min-h-0 flex-1 place-items-center p-6">
            <EmptyState
              title="Start a conversation"
              description="Replies come from the model your routing policy selects. If only the deterministic local fallback is configured, replies are labelled simulated and are not produced by a language model."
            />
          </div>
        ) : chat.messages.length === 0 && agents.turns.length === 0 ? (
          <div className="grid min-h-0 flex-1 place-items-center p-6">
            <EmptyState title="This conversation has no messages" />
          </div>
        ) : (
          <MessageList messages={chat.messages} busy={chat.streaming} onRetry={chat.retry} onFeedback={onFeedback} trailing={trailing} trailingKey={`${agents.turns.length}:${lastTurn?.state}:${lastTurn?.executions?.length ?? -1}`} />
        )}

        {chat.error && (
          <div className="px-4 pb-2">
            <ErrorState
              title={chat.error.code === "system_stopped" ? "Generation blocked: STOP is engaged" : "Generation failed"}
              message={chat.error.message}
              requestId={chat.error.requestId}
            />
          </div>
        )}
        <PendingApprovals refreshKey={approvalKey + agents.turns.length + agents.turns.filter((t) => t.state === "approval_required").length} />
        {task && <TaskPanel task={task} onClose={() => setTask(null)} />}

        <Composer
          streaming={chat.streaming}
          disabled={chat.loading || agents.running}
          models={models}
          modelsNote={modelsNote}
          modelId={modelId}
          onModelChange={setModelId}
          attachments={attachments}
          uploading={uploading}
          uploadError={uploadError}
          onFiles={onFiles}
          onRemoveAttachment={removeAttachment}
          onSend={onSend}
          onStop={chat.stop}
          onRunTask={kinds === null ? null : runTask}
          canRunTask={llmKind !== null && !task && !agentKey && !research}
          roster={roster}
          rosterNote={rosterNote}
          agentKey={agentKey}
          onAgentChange={setAgentKey}
          research={research}
          onResearchChange={setResearch}
          researchBlocked={researchBlocked}
          sourcesNote={sourcesNote}
        />
      </section>

      <Dialog
        open={renaming}
        onClose={() => setRenaming(false)}
        title="Rename conversation"
        footer={
          <>
            <Button onClick={() => setRenaming(false)}>Cancel</Button>
            <Button
              variant="primary"
              disabled={!title.trim()}
              onClick={() => {
                setRenaming(false);
                void patch({ title: title.trim() }, "Renamed");
              }}
            >
              Save
            </Button>
          </>
        }
      >
        <label className="block text-xs text-muted" htmlFor="rename-title">Title</label>
        <Input id="rename-title" value={title} maxLength={200} onChange={(e) => setTitle(e.target.value)} />
      </Dialog>
      <Dialog
        open={deleting}
        onClose={() => setDeleting(false)}
        title="Delete this conversation?"
        description="It is hidden from your list (soft delete). This cannot be undone from the UI."
        footer={
          <>
            <Button onClick={() => setDeleting(false)}>Cancel</Button>
            <Button variant="danger" onClick={doDelete}>Delete</Button>
          </>
        }
      />
    </div>
  );
}
