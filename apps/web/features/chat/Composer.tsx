"use client";

import { useRef, useState, type KeyboardEvent } from "react";
import { Badge, Button } from "@/components/ui";
import { ALLOWED_UPLOAD_TYPES, type ModelOut, type UploadOut } from "@/lib/api/types";
import type { RosterEntry } from "./agent-types";
import { formatBytes } from "./util";

const ACCEPT = Object.values(ALLOWED_UPLOAD_TYPES).flat().join(",");

export function Composer({
  streaming,
  disabled,
  models,
  modelsNote,
  modelId,
  onModelChange,
  attachments,
  uploading,
  uploadError,
  onFiles,
  onRemoveAttachment,
  onSend,
  onStop,
  onRunTask,
  canRunTask,
  roster,
  rosterNote,
  agentKey,
  onAgentChange,
  research,
  onResearchChange,
  researchBlocked,
  sourcesNote,
}: {
  streaming: boolean;
  disabled: boolean;
  models: ModelOut[] | null;
  modelsNote: string | null;
  modelId: string | null;
  onModelChange: (id: string | null) => void;
  attachments: UploadOut[];
  uploading: boolean;
  uploadError: string | null;
  onFiles: (files: File[]) => void;
  onRemoveAttachment: (id: string) => void;
  onSend: (text: string) => boolean;
  onStop: () => void;
  onRunTask: ((text: string) => boolean) | null;
  canRunTask: boolean;
  roster: RosterEntry[] | null;
  rosterNote: string | null;
  agentKey: string | null;
  onAgentChange: (key: string | null) => void;
  research: boolean;
  onResearchChange: (v: boolean) => void;
  /** Non-null when research mode cannot be used; shown as the reason. */
  researchBlocked: string | null;
  sourcesNote: string | null;
}) {
  const [text, setText] = useState("");
  const fileRef = useRef<HTMLInputElement>(null);
  const blocked = disabled || streaming;
  const empty = text.trim().length === 0;

  const submit = () => {
    if (blocked || empty) return;
    if (onSend(text.trim())) setText("");
  };
  const key = (e: KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
      e.preventDefault();
      submit();
    }
  };

  return (
    <div className="border-t border-line bg-bg-2/60 p-3 sm:p-4">
      {(attachments.length > 0 || uploading || uploadError) && (
        <ul className="mb-2 flex flex-wrap items-center gap-2" aria-label="Attachments">
          {attachments.map((a) => (
            <li key={a.id} className="flex items-center gap-1.5 rounded-full border border-line-strong bg-white/4 py-1 pl-3 pr-1 text-xs">
              <span className="max-w-48 truncate">{a.filename}</span>
              <span className="text-muted">{formatBytes(a.size_bytes)}</span>
              {a.scan_verdict !== "clean" && <Badge tone="warm">{a.scan_verdict}: not attached</Badge>}
              <button type="button" onClick={() => onRemoveAttachment(a.id)} aria-label={`Remove ${a.filename}`} className="grid size-6 place-items-center rounded-full text-muted hover:bg-white/10 hover:text-text">
                ×
              </button>
            </li>
          ))}
          {uploading && <li className="text-xs text-muted" role="status">Uploading…</li>}
          {uploadError && <li className="text-xs text-danger" role="alert">{uploadError}</li>}
        </ul>
      )}
      <div className="rounded-xl border border-line-strong bg-bg-2 focus-within:border-accent/60">
        <label htmlFor="chat-input" className="sr-only">Message</label>
        <textarea
          id="chat-input"
          value={text}
          onChange={(e) => setText(e.target.value)}
          onKeyDown={key}
          rows={2}
          maxLength={100000}
          disabled={disabled}
          placeholder="Message Aurora. Enter to send, Shift+Enter for a new line."
          className="block max-h-52 min-h-14 w-full resize-y bg-transparent px-3 pt-3 text-sm outline-none placeholder:text-muted/70 focus-visible:outline-none"
        />
        <div className="flex flex-wrap items-center gap-2 px-2 pb-2">
          <input
            ref={fileRef}
            type="file"
            multiple
            accept={ACCEPT}
            hidden
            onChange={(e) => {
              const files = Array.from(e.target.files ?? []);
              e.target.value = "";
              if (files.length) onFiles(files);
            }}
          />
          <Button size="sm" variant="ghost" onClick={() => fileRef.current?.click()} disabled={disabled || uploading || attachments.length >= 10}>
            Attach
          </Button>
          <label className="flex items-center gap-1.5 text-xs text-muted">
            <span className="sr-only sm:not-sr-only">Model</span>
            <select
              value={modelId ?? ""}
              onChange={(e) => onModelChange(e.target.value || null)}
              disabled={streaming}
              aria-label="Model"
              className="h-8 max-w-48 rounded-md border border-line-strong bg-bg-2 px-2 text-xs text-text"
            >
              <option value="">Auto (routing policy)</option>
              {(models ?? []).map((m) => (
                <option key={m.id} value={m.id}>
                  {m.display_name}
                  {m.simulated ? " (simulated)" : ""}
                </option>
              ))}
            </select>
          </label>
          {modelsNote && <span className="text-[11px] text-muted">{modelsNote}</span>}
          <label className="flex items-center gap-1.5 text-xs text-muted">
            <span className="sr-only sm:not-sr-only">Agent</span>
            <select
              value={research ? "" : (agentKey ?? "")}
              onChange={(e) => onAgentChange(e.target.value || null)}
              disabled={streaming || research}
              aria-label="Agent"
              className="h-8 max-w-44 rounded-md border border-line-strong bg-bg-2 px-2 text-xs text-text"
            >
              <option value="">{research ? "Researcher (research mode)" : "None (plain chat)"}</option>
              {(roster ?? []).map((a) => (
                <option key={a.key} value={a.key} disabled={!a.seeded || !a.enabled}>
                  {a.name}
                  {!a.seeded ? " (not seeded)" : !a.enabled ? " (disabled)" : ""}
                </option>
              ))}
            </select>
          </label>
          <button
            type="button"
            role="switch"
            aria-checked={research}
            disabled={streaming || researchBlocked !== null}
            title={researchBlocked ?? "Answer with the researcher agent over the research sources, with verifiable citations"}
            onClick={() => onResearchChange(!research)}
            className="inline-flex h-8 items-center gap-1.5 rounded-md border border-line-strong px-2 text-xs text-muted hover:text-text disabled:cursor-not-allowed disabled:opacity-50 aria-checked:border-accent/60 aria-checked:text-accent"
          >
            <span aria-hidden className={research ? "size-2 rounded-full bg-accent" : "size-2 rounded-full border border-current"} />
            Research mode
          </button>
          {(rosterNote || (research && sourcesNote) || researchBlocked) && (
            <span className="text-[11px] text-muted">{rosterNote ?? researchBlocked ?? sourcesNote}</span>
          )}
          <span className="flex-1" />
          {onRunTask && (
            <Button
              size="sm"
              variant="ghost"
              disabled={blocked || empty || !canRunTask}
              title={canRunTask ? "Run this prompt as a background task with live progress" : "The llm.complete task kind is not available"}
              onClick={() => {
                if (onRunTask(text.trim())) setText("");
              }}
            >
              Run as task
            </Button>
          )}
          {streaming ? (
            <Button size="sm" variant="danger" onClick={onStop}>
              Stop
            </Button>
          ) : (
            <Button size="sm" variant="primary" onClick={submit} disabled={blocked || empty}>
              Send
            </Button>
          )}
        </div>
      </div>
    </div>
  );
}
