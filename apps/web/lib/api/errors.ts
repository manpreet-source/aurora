import type { ErrorBody } from "./types";

/** Error codes from the backend envelope (CONTRACT section 4) plus client-side codes. */
export type ApiErrorCode =
  | "bad_request"
  | "unauthorized"
  | "auth_unavailable"
  | "forbidden"
  | "permission_denied"
  | "policy_denied"
  | "tenant_mismatch"
  | "not_found"
  | "conflict"
  | "approval_required"
  | "idempotency_key_reuse"
  | "payload_too_large"
  | "unsupported_media_type"
  | "validation_error"
  | "injection_blocked"
  | "system_stopped"
  | "rate_limited"
  | "budget_exceeded"
  | "internal_error"
  | "not_implemented"
  | "upstream_error"
  | "unavailable"
  // client-side
  | "network_error"
  | "stream_interrupted"
  | "invalid_response"
  | "http_error";

export interface ValidationIssue {
  loc: Array<string | number>;
  msg: string;
  type: string;
}

/** Thrown for every non-2xx response and for transport failures (status 0). */
export class ApiError extends Error {
  readonly status: number;
  readonly code: ApiErrorCode | (string & {});
  readonly details: unknown;
  readonly requestId: string | null;
  /** Seconds from the Retry-After header, when present. */
  readonly retryAfter: number | null;

  constructor(init: {
    status: number;
    code: string;
    message: string;
    details?: unknown;
    requestId?: string | null;
    retryAfter?: number | null;
    cause?: unknown;
  }) {
    super(init.message, init.cause === undefined ? undefined : { cause: init.cause });
    this.name = "ApiError";
    this.status = init.status;
    this.code = init.code;
    this.details = init.details ?? null;
    this.requestId = init.requestId ?? null;
    this.retryAfter = init.retryAfter ?? null;
  }

  /** Field-level issues for `validation_error`, else []. */
  get validationIssues(): ValidationIssue[] {
    const d = this.details as { errors?: unknown } | null;
    if (this.code !== "validation_error" || !d || !Array.isArray(d.errors)) return [];
    return d.errors.filter(
      (e): e is ValidationIssue => !!e && typeof e === "object" && typeof (e as ValidationIssue).msg === "string",
    );
  }

  /** `approval_required` carries the approval to wait on. */
  get approvalId(): string | null {
    const d = this.details as { approval_id?: unknown } | null;
    return this.code === "approval_required" && typeof d?.approval_id === "string" ? d.approval_id : null;
  }
}

export const isApiError = (e: unknown): e is ApiError => e instanceof ApiError;

export const isAbortError = (e: unknown): boolean =>
  (e instanceof DOMException && e.name === "AbortError") ||
  (typeof e === "object" && e !== null && (e as { name?: string }).name === "AbortError");

const FALLBACK_CODES: Record<number, string> = {
  400: "bad_request",
  401: "unauthorized",
  403: "forbidden",
  404: "not_found",
  409: "conflict",
  413: "payload_too_large",
  415: "unsupported_media_type",
  422: "validation_error",
  423: "system_stopped",
  429: "rate_limited",
  500: "internal_error",
  501: "not_implemented",
  502: "upstream_error",
  503: "unavailable",
};

function isEnvelope(v: unknown): v is { error: ErrorBody } {
  if (typeof v !== "object" || v === null) return false;
  const e = (v as { error?: unknown }).error;
  return typeof e === "object" && e !== null && typeof (e as ErrorBody).code === "string";
}

/** Map a non-2xx Response to ApiError. Falls back to status-derived code when the body is not the envelope. */
export async function errorFromResponse(res: Response): Promise<ApiError> {
  const headerReq = res.headers.get("X-Request-ID");
  const ra = Number(res.headers.get("Retry-After"));
  const retryAfter = Number.isFinite(ra) && res.headers.has("Retry-After") ? ra : null;
  let parsed: unknown = null;
  try {
    parsed = await res.json();
  } catch {
    parsed = null; // non-JSON body (proxy error page etc.): handled by the fallback below, not hidden.
  }
  if (isEnvelope(parsed)) {
    const b = parsed.error;
    return new ApiError({
      status: res.status,
      code: b.code,
      message: b.message || res.statusText || b.code,
      details: b.details,
      requestId: b.request_id ?? headerReq,
      retryAfter,
    });
  }
  return new ApiError({
    status: res.status,
    code: FALLBACK_CODES[res.status] ?? "http_error",
    message: `Unexpected response (HTTP ${res.status}${res.statusText ? ` ${res.statusText}` : ""})`,
    requestId: headerReq,
    retryAfter,
  });
}

export function networkError(cause: unknown): ApiError {
  return new ApiError({
    status: 0,
    code: "network_error",
    message: "Could not reach the Aurora API. Check that the backend is running.",
    cause,
  });
}

const FRIENDLY: Partial<Record<string, string>> = {
  unauthorized: "Your session has expired. Sign in again.",
  permission_denied: "You do not have permission to do that.",
  forbidden: "You do not have permission to do that.",
  policy_denied: "Blocked by a security policy.",
  approval_required: "This action needs approval before it can run.",
  system_stopped: "The STOP switch is engaged. Release it to continue.",
  rate_limited: "Too many attempts. Try again shortly.",
  budget_exceeded: "A budget limit has been reached.",
  injection_blocked: "The content was blocked by the injection scanner.",
  unavailable: "This capability is unavailable right now.",
  upstream_error: "The upstream model provider returned an error.",
  network_error: "Could not reach the Aurora API.",
  internal_error: "Internal server error.",
  not_implemented: "Not implemented in this phase.",
};

/** Message safe to show in the UI; includes the request id for support when available. */
export function describeError(e: unknown): string {
  if (isApiError(e)) {
    const base = e.code === "validation_error" || !FRIENDLY[e.code] ? e.message : (FRIENDLY[e.code] as string);
    const issues = e.validationIssues;
    const detail = issues.length
      ? ` (${issues.map((i) => `${i.loc.filter((l) => l !== "body").join(".")}: ${i.msg}`).join("; ")})`
      : "";
    return `${base}${detail}${e.requestId ? ` [request ${e.requestId}]` : ""}`;
  }
  return e instanceof Error ? e.message : "Unknown error";
}
