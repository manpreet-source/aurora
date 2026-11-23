/**
 * Deterministic force-directed layout (Fruchterman-Reingold style) run to completion synchronously.
 * No animation is involved, so reduced-motion users see the same static result. Pure and unit-tested.
 */
export interface LayoutNode { id: string }
export interface LayoutLink { source: string; target: string }
export interface Point { x: number; y: number }

export function forceLayout(nodes: LayoutNode[], links: LayoutLink[], width: number, height: number, iterations = 220): Map<string, Point> {
  const n = nodes.length;
  const pos = new Map<string, Point>();
  if (n === 0) return pos;
  const cx = width / 2;
  const cy = height / 2;
  const r0 = Math.min(width, height) * 0.35;
  // Deterministic start: ring ordered by input order.
  nodes.forEach((node, i) => {
    const a = (2 * Math.PI * i) / n;
    pos.set(node.id, { x: cx + r0 * Math.cos(a), y: cy + r0 * Math.sin(a) });
  });
  if (n === 1) { pos.set(nodes[0]!.id, { x: cx, y: cy }); return pos; }
  const k = Math.sqrt((width * height) / n) * 0.7;
  const valid = links.filter((l) => l.source !== l.target && pos.has(l.source) && pos.has(l.target));
  const disp = new Map<string, Point>();
  let temp = Math.min(width, height) / 8;
  for (let it = 0; it < iterations; it++) {
    for (const node of nodes) disp.set(node.id, { x: 0, y: 0 });
    for (let i = 0; i < n; i++) {
      const a = pos.get(nodes[i]!.id)!;
      for (let j = i + 1; j < n; j++) {
        const b = pos.get(nodes[j]!.id)!;
        let dx = a.x - b.x;
        let dy = a.y - b.y;
        let d = Math.hypot(dx, dy);
        if (d < 0.01) { dx = 0.01 * (i + 1); dy = 0.01 * (j + 1); d = Math.hypot(dx, dy); }
        const f = (k * k) / d;
        const da = disp.get(nodes[i]!.id)!;
        const db = disp.get(nodes[j]!.id)!;
        da.x += (dx / d) * f; da.y += (dy / d) * f;
        db.x -= (dx / d) * f; db.y -= (dy / d) * f;
      }
    }
    for (const l of valid) {
      const a = pos.get(l.source)!;
      const b = pos.get(l.target)!;
      const dx = a.x - b.x;
      const dy = a.y - b.y;
      const d = Math.max(Math.hypot(dx, dy), 0.01);
      const f = (d * d) / k;
      const da = disp.get(l.source)!;
      const db = disp.get(l.target)!;
      da.x -= (dx / d) * f; da.y -= (dy / d) * f;
      db.x += (dx / d) * f; db.y += (dy / d) * f;
    }
    for (const node of nodes) {
      const p = pos.get(node.id)!;
      const d = disp.get(node.id)!;
      // gentle gravity keeps disconnected components on screen
      d.x += (cx - p.x) * 0.05 * k / 10;
      d.y += (cy - p.y) * 0.05 * k / 10;
      const len = Math.max(Math.hypot(d.x, d.y), 0.01);
      const step = Math.min(len, temp);
      p.x = Math.min(width - 16, Math.max(16, p.x + (d.x / len) * step));
      p.y = Math.min(height - 16, Math.max(16, p.y + (d.y / len) * step));
    }
    temp *= 0.97;
  }
  return pos;
}
