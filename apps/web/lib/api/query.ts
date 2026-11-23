import type { Page } from "./types";

export type QueryValue = string | number | boolean | null | undefined | ReadonlyArray<string | number | boolean>;
export type QueryParams = Record<string, QueryValue>;

/** Build a query string ("?a=1&b=2" or ""). Skips null/undefined/empty-string; arrays become repeated keys. */
export function buildQuery(params?: object): string {
  if (!params) return "";
  const sp = new URLSearchParams();
  for (const [k, v] of Object.entries(params as QueryParams)) {
    if (v === undefined || v === null || v === "") continue;
    if (Array.isArray(v)) for (const x of v) sp.append(k, String(x));
    else sp.append(k, String(v));
  }
  const s = sp.toString();
  return s ? `?${s}` : "";
}

export type PageFetcher<T> = (cursor: string | null, signal?: AbortSignal) => Promise<Page<T>>;

/** Follow next_cursor until exhausted or `maxPages` reached. `truncated` is true when more pages exist. */
export async function fetchAllPages<T>(
  fetchPage: PageFetcher<T>,
  opts: { maxPages?: number; signal?: AbortSignal } = {},
): Promise<{ items: T[]; truncated: boolean }> {
  const maxPages = opts.maxPages ?? 20;
  const items: T[] = [];
  let cursor: string | null = null;
  for (let i = 0; i < maxPages; i++) {
    opts.signal?.throwIfAborted();
    const page: Page<T> = await fetchPage(cursor, opts.signal);
    items.push(...page.items);
    if (!page.next_cursor) return { items, truncated: false };
    cursor = page.next_cursor;
  }
  return { items, truncated: true };
}

/** Append a page, dropping items already present (by key) so overlapping pages never duplicate rows. */
export function mergePage<T>(existing: readonly T[], incoming: readonly T[], key: (t: T) => string): T[] {
  const seen = new Set(existing.map(key));
  return [...existing, ...incoming.filter((t) => !seen.has(key(t)))];
}
