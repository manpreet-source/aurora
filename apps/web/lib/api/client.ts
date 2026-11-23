import { ApiError, errorFromResponse, isAbortError, networkError } from "./errors";
import { buildQuery } from "./query";
import { redirectToLogin, singleFlightRefresh } from "./session";

export const DEFAULT_API_BASE = "/api/v1";
const UNSAFE = new Set(["POST", "PUT", "PATCH", "DELETE"]);
/** Auth endpoints never trigger the refresh-and-retry flow. */
const NO_REFRESH = new Set(["/auth/login", "/auth/register", "/auth/refresh", "/auth/logout"]);

export interface ClientConfig {
  baseUrl?: string;
  fetch?: typeof fetch;
  /** Reads the aurora_csrf cookie. Default: document.cookie. */
  getCsrfToken?: () => string | null;
  /** Called once a 401 could not be recovered via /auth/refresh. Default: redirect to /login in the browser. */
  onUnauthorized?: () => void;
}

export interface RequestOptions {
  query?: object;
  body?: unknown;
  signal?: AbortSignal;
  headers?: Record<string, string>;
  /** Sent as Idempotency-Key (<=128 chars) on routes that honour it. */
  idempotencyKey?: string;
  accept?: string;
}

export function readCsrfCookie(): string | null {
  if (typeof document === "undefined") return null;
  for (const part of document.cookie.split(";")) {
    const [k, ...v] = part.trim().split("=");
    if (k === "aurora_csrf") return decodeURIComponent(v.join("="));
  }
  return null;
}

const defaultOnUnauthorized = redirectToLogin;

export class ApiClient {
  private readonly baseUrl: string;
  private readonly fetchImpl: () => typeof fetch;
  private readonly csrf: () => string | null;
  private readonly onUnauthorized: () => void;

  constructor(cfg: ClientConfig = {}) {
    this.baseUrl = (cfg.baseUrl ?? process.env.NEXT_PUBLIC_API_BASE ?? DEFAULT_API_BASE).replace(/\/$/, "");
    const f = cfg.fetch;
    this.fetchImpl = () => f ?? globalThis.fetch.bind(globalThis);
    this.csrf = cfg.getCsrfToken ?? readCsrfCookie;
    this.onUnauthorized = cfg.onUnauthorized ?? defaultOnUnauthorized;
  }

  /** One in-flight refresh shared by all concurrent 401s (also across the other API layers). */
  private refreshSession(): Promise<boolean> {
    return singleFlightRefresh(async () => (await this.send("POST", "/auth/refresh", {})).ok);
  }

  private send(method: string, path: string, opts: RequestOptions): Promise<Response> {
    const headers: Record<string, string> = { Accept: opts.accept ?? "application/json", ...opts.headers };
    let body: BodyInit | undefined;
    if (opts.body instanceof FormData) {
      body = opts.body; // browser sets the multipart boundary
    } else if (opts.body !== undefined) {
      headers["Content-Type"] = "application/json";
      body = JSON.stringify(opts.body);
    }
    if (UNSAFE.has(method)) {
      const t = this.csrf();
      if (t) headers["X-CSRF-Token"] = t;
    }
    if (opts.idempotencyKey) headers["Idempotency-Key"] = opts.idempotencyKey;
    return this.fetchImpl()(`${this.baseUrl}${path}${buildQuery(opts.query)}`, {
      method,
      headers,
      body,
      credentials: "include",
      signal: opts.signal,
    });
  }

  /**
   * Low-level request returning the raw Response. Handles transport errors, one transparent
   * refresh-and-retry on 401, and throws ApiError for any non-2xx.
   */
  async fetchRaw(method: string, path: string, opts: RequestOptions = {}): Promise<Response> {
    const attempt = async (): Promise<Response> => {
      try {
        return await this.send(method, path, opts);
      } catch (e) {
        if (isAbortError(e)) throw e;
        throw networkError(e);
      }
    };
    let res = await attempt();
    if (res.status === 401 && !NO_REFRESH.has(path)) {
      const first = await errorFromResponse(res.clone());
      if (first.code !== "auth_unavailable" && (await this.refreshSession())) {
        res = await attempt();
      }
      if (res.status === 401) {
        this.onUnauthorized();
        throw await errorFromResponse(res);
      }
    }
    if (!res.ok) throw await errorFromResponse(res);
    return res;
  }

  /** Typed JSON request. 204 resolves to undefined. */
  async request<T>(method: string, path: string, opts: RequestOptions = {}): Promise<T> {
    const res = await this.fetchRaw(method, path, opts);
    if (res.status === 204) return undefined as T;
    try {
      return (await res.json()) as T;
    } catch (e) {
      throw new ApiError({
        status: res.status,
        code: "invalid_response",
        message: "The server returned a response that is not valid JSON.",
        requestId: res.headers.get("X-Request-ID"),
        cause: e,
      });
    }
  }

  get<T>(path: string, query?: object, signal?: AbortSignal): Promise<T> {
    return this.request<T>("GET", path, { query, signal });
  }
  post<T>(path: string, body?: unknown, o: RequestOptions = {}): Promise<T> {
    return this.request<T>("POST", path, { ...o, body });
  }
  put<T>(path: string, body?: unknown, o: RequestOptions = {}): Promise<T> {
    return this.request<T>("PUT", path, { ...o, body });
  }
  patch<T>(path: string, body?: unknown, o: RequestOptions = {}): Promise<T> {
    return this.request<T>("PATCH", path, { ...o, body });
  }
  delete<T = void>(path: string, o: RequestOptions = {}): Promise<T> {
    return this.request<T>("DELETE", path, o);
  }
}

/** Shared default client for the app. */
export const apiClient = new ApiClient();

/** Fresh random idempotency key for create-style calls. */
export function newIdempotencyKey(): string {
  return globalThis.crypto.randomUUID();
}
