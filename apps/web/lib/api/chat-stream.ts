import type { ApiError } from "./errors";
import type { ChatEvent, ChatMeta, ChatUsage } from "./types";

export type ChatStreamPhase = "idle" | "connecting" | "streaming" | "done" | "stopped" | "error";

export interface ChatStreamState {
  phase: ChatStreamPhase;
  meta: ChatMeta | null;
  text: string;
  usage: ChatUsage | null;
  finishReason: string | null;
  stopReason: string | null;
  error: { code: string; message: string; retryable: boolean; requestId?: string | null } | null;
  /** Last token index seen; used to ignore duplicates. */
  lastIndex: number;
}

export const initialChatStream: ChatStreamState = {
  phase: "idle",
  meta: null,
  text: "",
  usage: null,
  finishReason: null,
  stopReason: null,
  error: null,
  lastIndex: -1,
};

export type ChatAction =
  | { kind: "start" }
  | { kind: "event"; event: ChatEvent }
  | { kind: "fail"; error: ApiError | Error }
  | { kind: "abort" }
  | { kind: "reset" };

/** Pure reducer: folds SSE events into UI state. `simulated` comes from `meta`, never inferred. */
export function chatStreamReducer(s: ChatStreamState, a: ChatAction): ChatStreamState {
  switch (a.kind) {
    case "reset":
      return initialChatStream;
    case "start":
      return { ...initialChatStream, phase: "connecting" };
    case "abort":
      return s.phase === "connecting" || s.phase === "streaming" ? { ...s, phase: "stopped", stopReason: "client_abort" } : s;
    case "fail": {
      const e = a.error as Partial<ApiError> & Error;
      return {
        ...s,
        phase: "error",
        error: {
          code: e.code ?? "client_error",
          message: e.message,
          retryable: e.code === "network_error" || e.code === "stream_interrupted" || e.status === 503,
          requestId: e.requestId ?? null,
        },
      };
    }
    case "event": {
      const ev = a.event;
      switch (ev.type) {
        case "meta":
          return { ...s, phase: "streaming", meta: ev.data };
        case "route":
          return { ...s, meta: s.meta ? { ...s.meta, ...ev.data } : s.meta };
        case "token":
          if (ev.data.index <= s.lastIndex) return s;
          return { ...s, phase: "streaming", text: s.text + ev.data.delta, lastIndex: ev.data.index };
        case "usage":
          return { ...s, usage: ev.data };
        case "done":
          return { ...s, phase: "done", finishReason: ev.data.finish_reason, usage: ev.data.usage ?? s.usage };
        case "stopped":
          return { ...s, phase: "stopped", stopReason: ev.data.reason };
        case "error":
          return { ...s, phase: "error", error: { ...ev.data } };
        default:
          return s;
      }
    }
  }
}

export const isChatBusy = (s: ChatStreamState): boolean => s.phase === "connecting" || s.phase === "streaming";
