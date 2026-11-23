"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import type { ChatEvent, ChatMeta, MessageOut, UUID } from "@/lib/api/types";
import { chatApi, errorInfo } from "./api";

export interface ChatError {
  message: string;
  requestId: string | null;
  code: string | null;
  retryable: boolean;
}
export interface SendOptions {
  message: string;
  modelId: UUID | null;
  attachments: UUID[];
}

const PENDING_USER = "pending-user";
const PENDING_ASSISTANT = "pending-assistant";

/** Streaming chat state for one visible conversation. Server state is re-read after every terminal event. */
export function useChat(conversationId: UUID | null, onConversation: (id: UUID) => void, onActivity: () => void) {
  const [messages, setMessages] = useState<MessageOut[]>([]);
  const [loading, setLoading] = useState(false);
  const [loadError, setLoadError] = useState<ChatError | null>(null);
  const [streaming, setStreaming] = useState(false);
  const [error, setError] = useState<ChatError | null>(null);
  const [meta, setMeta] = useState<ChatMeta | null>(null);
  const abort = useRef<AbortController | null>(null);
  const live = useRef<{ conversationId: UUID | null; assistantId: UUID | null }>({ conversationId: null, assistantId: null });
  const skipLoad = useRef<UUID | null>(null);
  const seq = useRef(0);

  const reload = useCallback(async (id: UUID) => {
    const mySeq = ++seq.current;
    try {
      const list = await chatApi.messages(id);
      if (mySeq === seq.current) setMessages(list);
    } catch (e) {
      if (mySeq === seq.current) setLoadError({ ...errorInfo(e), retryable: true });
    }
  }, []);

  // Load history when the selected conversation changes (not when we just created it by streaming).
  useEffect(() => {
    // The id changed because our own stream just created this conversation: keep that stream and its state.
    if (conversationId && skipLoad.current === conversationId) {
      skipLoad.current = null;
      return;
    }
    abort.current?.abort();
    setError(null);
    setLoadError(null);
    setMeta(null);
    setStreaming(false);
    if (!conversationId) {
      seq.current++;
      setMessages([]);
      return;
    }
    let cancelled = false;
    setLoading(true);
    setMessages([]);
    reload(conversationId).finally(() => !cancelled && setLoading(false));
    return () => {
      cancelled = true;
    };
  }, [conversationId, reload]);

  useEffect(() => () => abort.current?.abort(), []);

  const consume = useCallback(
    async (events: AsyncGenerator<ChatEvent>, ctl: AbortController, startConv: UUID | null) => {
      live.current = { conversationId: startConv, assistantId: null };
      let convId = startConv;
      try {
        for await (const ev of events) {
          if (ev.type === "meta") {
            setMeta(ev.data);
            live.current = { conversationId: ev.data.conversation_id, assistantId: ev.data.assistant_message_id };
            const created = !convId;
            convId = ev.data.conversation_id;
            if (created) {
              skipLoad.current = convId;
              onConversation(convId);
            }
            setMessages((ms) =>
              ms.map((m) =>
                m.id === PENDING_USER
                  ? { ...m, id: ev.data.user_message_id, conversation_id: convId! }
                  : m.id === PENDING_ASSISTANT
                    ? { ...m, id: ev.data.assistant_message_id, conversation_id: convId!, model_name: ev.data.model_name, provider_kind: ev.data.provider_kind, simulated: ev.data.simulated }
                    : m,
              ),
            );
          } else if (ev.type === "route") {
            setMeta((m) => (m ? { ...m, ...ev.data } : m));
            setMessages((ms) =>
              ms.map((m) =>
                m.id === live.current.assistantId || m.id === PENDING_ASSISTANT
                  ? { ...m, model_name: ev.data.model_name, provider_kind: ev.data.provider_kind, simulated: ev.data.simulated }
                  : m,
              ),
            );
          } else if (ev.type === "token") {
            const target = live.current.assistantId ?? PENDING_ASSISTANT;
            setMessages((ms) => ms.map((m) => (m.id === target ? { ...m, content: m.content + ev.data.delta } : m)));
          } else if (ev.type === "error") {
            setError({ message: ev.data.message, code: ev.data.code, requestId: null, retryable: ev.data.retryable });
          }
          // done / stopped / usage need no local state: the authoritative message is re-read below.
        }
      } catch (e) {
        if (!(e instanceof DOMException && e.name === "AbortError")) setError({ ...errorInfo(e), retryable: true });
      } finally {
        if (abort.current === ctl) {
          abort.current = null;
          setStreaming(false);
        }
        if (convId) {
          await reload(convId);
          onActivity();
        } else {
          setMessages((ms) => ms.filter((m) => m.id !== PENDING_USER && m.id !== PENDING_ASSISTANT));
        }
      }
    },
    [onActivity, onConversation, reload],
  );

  const send = useCallback(
    (o: SendOptions) => {
      if (abort.current) return;
      const ctl = new AbortController();
      abort.current = ctl;
      setError(null);
      setStreaming(true);
      const now = new Date().toISOString();
      const base = { conversation_id: conversationId ?? "", prompt_tokens: null, completion_tokens: null, parent_id: null, feedback: null, created_at: now, model_name: null, provider_kind: null, simulated: false } as const;
      setMessages((ms) => [
        ...ms,
        { ...base, id: PENDING_USER, role: "user", content: o.message, status: "complete", attachments: o.attachments },
        { ...base, id: PENDING_ASSISTANT, role: "assistant", content: "", status: "streaming", attachments: [] },
      ]);
      void consume(chatApi.stream({ conversation_id: conversationId, message: o.message, model_id: o.modelId, attachments: o.attachments }, ctl.signal), ctl, conversationId);
    },
    [consume, conversationId],
  );

  const retry = useCallback(
    (messageId: UUID) => {
      if (abort.current || !conversationId) return;
      const ctl = new AbortController();
      abort.current = ctl;
      setError(null);
      setStreaming(true);
      const now = new Date().toISOString();
      setMessages((ms) => [
        ...ms,
        { id: PENDING_ASSISTANT, conversation_id: conversationId, role: "assistant", content: "", status: "streaming", model_name: null, provider_kind: null, simulated: false, prompt_tokens: null, completion_tokens: null, parent_id: messageId, attachments: [], feedback: null, created_at: now },
      ]);
      void consume(chatApi.retry(messageId, ctl.signal), ctl, conversationId);
    },
    [consume, conversationId],
  );

  const stop = useCallback(async () => {
    const ctl = abort.current;
    if (!ctl) return;
    const { conversationId: cid, assistantId } = live.current;
    try {
      const r = await chatApi.stop(assistantId ? { message_id: assistantId } : { conversation_id: cid });
      // stopped=false: nothing server-side to stop (e.g. request not started yet) -> cancel the client request.
      if (!r.stopped) ctl.abort();
    } catch (e) {
      setError({ ...errorInfo(e), retryable: false });
      ctl.abort();
    }
  }, []);

  const setFeedback = useCallback((id: UUID, rating: "up" | "down" | null) => {
    setMessages((ms) => ms.map((m) => (m.id === id ? { ...m, feedback: rating } : m)));
  }, []);

  return { messages, loading, loadError, streaming, error, meta, send, retry, stop, setFeedback, reload };
}
