import type { ApiClient } from "./client";

export interface Download {
  blob: Blob;
  filename: string;
  contentType: string;
}

/** Parse the filename out of a Content-Disposition header (RFC 6266 subset). */
export function filenameFromDisposition(cd: string | null, fallback: string): string {
  const m = /filename\*?=(?:UTF-8'')?"?([^";]+)"?/i.exec(cd ?? "");
  if (!m?.[1]) return fallback;
  try {
    return decodeURIComponent(m[1]);
  } catch {
    return m[1];
  }
}

/** GET a raw attachment (export/download/content routes) as a Blob. Never rendered as HTML by callers. */
export async function download(c: ApiClient, path: string, query?: object, signal?: AbortSignal): Promise<Download> {
  const res = await c.fetchRaw("GET", path, { query, signal, accept: "*/*" });
  const last = path.split("?")[0]!.split("/").filter(Boolean).pop() ?? "download";
  return {
    blob: await res.blob(),
    filename: filenameFromDisposition(res.headers.get("Content-Disposition"), last),
    contentType: res.headers.get("Content-Type") ?? "application/octet-stream",
  };
}
