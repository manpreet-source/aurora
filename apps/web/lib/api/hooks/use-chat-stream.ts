"use client";

import { useCallback, useEffect, useReducer, useRef } from "react";
import { api } from "../endpoints";
import { isAbortError } from "../errors";
import { chatStreamReducer, initialChatStream, isChatBusy, type ChatStreamState } from "../chat-stream";
import type { ChatEvent, ChatStreamIn } from "../types";

export interface ChatStreamApi {
  state: ChatStreamState;
  busy: boolean;
  /** Send a message and stream the reply. Aborts any previous stream. */
  send: (body: ChatStreamIn) => Promise<void>;
  /** Regenerate an assistant message. */
  retry: (messageId: string) => Promise<void>;
  /** Abort the connection (server persists the partial message as `stopped`) and ask the server to stop. */
  stop: () => Promise<void>;
  reset: () => void;
}

/** Streaming chat over SSE with abort. Aborts automatically on unmount. */
export function useChatStream(): ChatStreamApi {
  const [state, dispatch] = useReducer(chatStreamReducer, initialChatStream);
  const ctrl = useRef<AbortController | null>(null);
  const stateRef = useRef(state);
  stateRef.current = state;

  useEffect(
    () => () => {
      ctrl.current?.abort();
    },
    [],
  );

  const run = useCallback(async (open: (signal: AbortSignal) => AsyncGenerator<{ event: ChatEvent }>) => {
    ctrl.current?.abort();
    const c = new AbortController();
    ctrl.current = c;
    dispatch({ kind: "start" });
    try {
      for await (const { event } of open(c.signal)) dispatch({ kind: "event", event });
    } catch (e) {
      if (isAbortError(e) || c.signal.aborted) return; // user stop: handled by stop()
      dispatch({ kind: "fail", error: e instanceof Error ? e : new Error(String(e)) });
    }
  }, []);

  const send = useCallback((body: ChatStreamIn) => run((s) => api.chat.stream(body, s)), [run]);
  const retry = useCallback((id: string) => run((s) => api.chat.retry(id, s)), [run]);

  const stop = useCallback(async () => {
    const meta = stateRef.current.meta;
    ctrl.current?.abort();
    dispatch({ kind: "abort" });
    if (meta) {
      try {
        await api.chat.stop({ message_id: meta.assistant_message_id });
      } catch (e) {
        dispatch({ kind: "fail", error: e instanceof Error ? e : new Error(String(e)) });
      }
    }
  }, []);

  const reset = useCallback(() => {
    ctrl.current?.abort();
    dispatch({ kind: "reset" });
  }, []);

  return { state, busy: isChatBusy(state), send, retry, stop, reset };
}
