export type Block = { kind: "text"; text: string } | { kind: "code"; lang: string; text: string };

/** Split message text into prose and fenced code blocks. Pure string handling; output is rendered as text nodes. */
export function splitBlocks(content: string): Block[] {
  const out: Block[] = [];
  const re = /```([^\n`]*)\n([\s\S]*?)(?:```|$)/g;
  let last = 0;
  let m: RegExpExecArray | null;
  while ((m = re.exec(content))) {
    if (m.index > last) out.push({ kind: "text", text: content.slice(last, m.index) });
    out.push({ kind: "code", lang: (m[1] ?? "").trim(), text: (m[2] ?? "").replace(/\n$/, "") });
    last = m.index + m[0].length;
    if (m[0].length === 0) re.lastIndex++;
  }
  if (last < content.length) out.push({ kind: "text", text: content.slice(last) });
  return out;
}
