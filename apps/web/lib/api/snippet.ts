export interface SnippetPart {
  text: string;
  mark: boolean;
}

const ENTITIES: Record<string, string> = {
  "&lt;": "<",
  "&gt;": ">",
  "&amp;": "&",
  "&quot;": '"',
  "&#39;": "'",
  "&#x27;": "'",
};
const unescapeEntities = (s: string): string => s.replace(/&(?:lt|gt|amp|quot|#39|#x27);/g, (m) => ENTITIES[m] ?? m);

/**
 * Parse a search snippet. The server HTML-escapes everything except `<mark>` wrappers.
 * Returns plain-text parts; render them as React text nodes (never as HTML).
 */
export function parseSnippet(snippet: string): SnippetPart[] {
  const parts: SnippetPart[] = [];
  const re = /<mark>([\s\S]*?)<\/mark>/g;
  let last = 0;
  for (let m = re.exec(snippet); m; m = re.exec(snippet)) {
    if (m.index > last) parts.push({ text: unescapeEntities(snippet.slice(last, m.index)), mark: false });
    parts.push({ text: unescapeEntities(m[1] ?? ""), mark: true });
    last = m.index + m[0].length;
  }
  if (last < snippet.length) parts.push({ text: unescapeEntities(snippet.slice(last)), mark: false });
  return parts;
}
