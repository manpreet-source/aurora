/** conversations + chat_stream + uploads contracts. */
import type { ISODateTime, UUID } from "./common";

export type MessageRole = "system" | "user" | "assistant" | "tool";
export type MessageStatus = "complete" | "streaming" | "stopped" | "error";

export interface ConversationOut {
  id: UUID;
  title: string;
  model_id: UUID | null;
  system_prompt: string | null;
  pinned: boolean;
  archived: boolean;
  message_count: number;
  last_message_at: ISODateTime | null;
  created_at: ISODateTime;
  updated_at: ISODateTime;
}
export interface ConversationCreate {
  title?: string | null;
  model_id?: UUID | null;
  system_prompt?: string | null;
}
export interface ConversationUpdate {
  title?: string | null;
  pinned?: boolean | null;
  archived?: boolean | null;
  model_id?: UUID | null;
  system_prompt?: string | null;
}
export interface ConversationListQuery {
  archived?: boolean;
  pinned?: boolean;
  /** Title filter. */
  q?: string;
}
export interface MessageOut {
  id: UUID;
  conversation_id: UUID;
  role: MessageRole;
  content: string;
  status: MessageStatus;
  model_name: string | null;
  provider_kind: string | null;
  /** UI must render a "simulated" badge when true. */
  simulated: boolean;
  prompt_tokens: number | null;
  completion_tokens: number | null;
  parent_id: UUID | null;
  attachments: UUID[];
  feedback: "up" | "down" | null;
  created_at: ISODateTime;
}
export interface SearchHit {
  conversation_id: UUID;
  conversation_title: string;
  message_id: UUID;
  role: MessageRole;
  /** Only `<mark>` is allowed markup; parse with `parseSnippet`, never render as HTML. */
  snippet: string;
  created_at: ISODateTime;
}

export interface ChatStreamIn {
  conversation_id?: UUID | null;
  message: string;
  model_id?: UUID | null;
  attachments?: UUID[];
  temperature?: number | null;
  max_tokens?: number | null;
}
export interface ChatStopIn {
  conversation_id?: UUID | null;
  message_id?: UUID | null;
}
export interface ChatStopOut {
  stopped: boolean;
}
export interface FeedbackIn {
  rating: "up" | "down";
  comment?: string | null;
  tags?: string[];
}
export interface FeedbackOut {
  message_id: UUID;
  rating: "up" | "down";
  comment: string | null;
  tags: string[];
  created_at: ISODateTime;
}

export interface ChatUsage {
  prompt_tokens?: number;
  completion_tokens?: number;
  total_tokens?: number;
  cost_usd?: number;
  latency_ms?: number;
}
export interface ChatMeta {
  conversation_id: UUID;
  user_message_id: UUID;
  assistant_message_id: UUID;
  model_id: UUID | null;
  model_name: string;
  provider_kind: string;
  simulated: boolean;
  label?: string | null;
}
/** Emitted when the gateway falls back to another model before the first token. */
export type ChatRoute = Pick<ChatMeta, "model_id" | "model_name" | "provider_kind" | "simulated" | "label">;
/** Discriminated union of chat SSE events (CONTRACT section 7). */
export type ChatEvent =
  | { type: "meta"; data: ChatMeta }
  | { type: "route"; data: ChatRoute }
  | { type: "token"; data: { delta: string; index: number } }
  | { type: "usage"; data: ChatUsage }
  | { type: "done"; data: { assistant_message_id: UUID; finish_reason: string; usage?: ChatUsage } }
  | { type: "stopped"; data: { assistant_message_id: UUID; reason: string } }
  | { type: "error"; data: { code: string; message: string; retryable: boolean } };

export type UploadPurpose = "chat_attachment" | "knowledge";
export interface UploadOut {
  id: UUID;
  filename: string;
  content_type: string;
  size_bytes: number;
  sha256: string;
  purpose: UploadPurpose;
  scan_verdict: "clean" | "suspicious" | "blocked" | (string & {});
  text_preview: string | null;
  created_at: ISODateTime;
}
export const ALLOWED_UPLOAD_TYPES: Readonly<Record<string, readonly string[]>> = {
  "text/plain": [".txt", ".log"],
  "text/markdown": [".md", ".markdown"],
  "text/csv": [".csv"],
  "application/json": [".json"],
  "application/pdf": [".pdf"],
  "image/png": [".png"],
  "image/jpeg": [".jpg", ".jpeg"],
};
export type ExportFormat = "json" | "markdown";
