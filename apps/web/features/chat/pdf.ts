import type { MessageOut } from "@/lib/api/types";
import { asCitations, type AgentTurn } from "./agent-types";

const esc = (s: string): string => s.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");

/** Build a standalone, script-free HTML document of the visible thread. All content is escaped. */
export function buildPrintHtml(title: string, messages: MessageOut[], turns: AgentTurn[]): string {
  const items: { at: string; html: string }[] = [];
  for (const m of messages) {
    if (m.id.startsWith("pending-")) continue;
    items.push({
      at: m.created_at,
      html: `<section><h3>${m.role === "user" ? "You" : "Aurora"}${m.simulated ? " (simulated output)" : ""}</h3><p class="meta">${esc(m.created_at)}${m.model_name ? " - " + esc(m.model_name) : ""}</p><pre>${esc(m.content)}</pre></section>`,
    });
  }
  for (const t of turns) {
    if (!t.out) continue;
    const cites = asCitations(t.out.output["citations"]);
    const summary = typeof t.out.output["summary"] === "string" ? (t.out.output["summary"] as string) : "";
    const list = cites.length
      ? `<h4>Sources</h4><ol>${cites.map((c) => `<li>[${esc(c.id)}] ${esc(c.title)}${c.ref ? " - " + esc(c.ref) : ""}${c.attribution ? "<br><small>" + esc(c.attribution) + "</small>" : ""}</li>`).join("")}</ol>`
      : "";
    items.push({
      at: t.createdAt,
      html: `<section><h3>Agent: ${esc(t.agentName)}${t.out.simulated ? " (simulated output)" : ""}</h3><p class="meta">Run ${esc(t.out.run_id)} - status ${esc(t.out.status)}. Request: ${esc(t.input)}</p><pre>${esc(summary || t.out.error || "(no summary)")}</pre>${list}</section>`,
    });
  }
  items.sort((a, b) => a.at.localeCompare(b.at));
  return `<!doctype html><html><head><meta charset="utf-8"><title>${esc(title)}</title><style>
body{font:13px/1.5 system-ui,sans-serif;color:#111;margin:24px}h1{font-size:18px}h3{margin:16px 0 0;font-size:13px}h4{margin:8px 0 2px}
.meta{color:#555;font-size:11px;margin:0}pre{white-space:pre-wrap;word-break:break-word;font:inherit;margin:4px 0}section{break-inside:avoid;border-bottom:1px solid #ddd;padding-bottom:8px}
</style></head><body><h1>${esc(title)}</h1><p class="meta">Exported from Aurora. Content reflects stored records; simulated output is labelled.</p>${items.map((i) => i.html).join("")}</body></html>`;
}

/** Opens the browser print dialog in a hidden iframe ("Save as PDF"). No server round trip, nothing leaves the browser. */
export function printThread(html: string): boolean {
  if (typeof document === "undefined") return false;
  const f = document.createElement("iframe");
  f.setAttribute("aria-hidden", "true");
  f.style.cssText = "position:fixed;right:0;bottom:0;width:0;height:0;border:0";
  document.body.appendChild(f);
  const w = f.contentWindow;
  if (!w) {
    f.remove();
    return false;
  }
  w.document.open();
  w.document.write(html);
  w.document.close();
  setTimeout(() => {
    w.focus();
    w.print();
    setTimeout(() => f.remove(), 2000);
  }, 100);
  return true;
}
