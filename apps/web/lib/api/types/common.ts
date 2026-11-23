/** Mirrors backend/aurora/contracts/common.py. Hand edits must follow the contract, never drift from it. */

export type UUID = string;
/** ISO-8601 datetime string (UTC). */
export type ISODateTime = string;
export type JsonObject = Record<string, unknown>;

export interface ErrorBody {
  code: string;
  message: string;
  details?: unknown;
  request_id?: string | null;
}
export interface ErrorResponse {
  error: ErrorBody;
}

export interface Page<T> {
  items: T[];
  next_cursor: string | null;
}

export interface Ok {
  ok: boolean;
}

export type RiskLevel = "low" | "medium" | "high" | "critical";
export type Maturity = "implemented" | "partial" | "simulated" | "planned" | "research";

/** Query params shared by cursor-paginated lists. */
export interface PageParams {
  limit?: number;
  cursor?: string | null;
}
