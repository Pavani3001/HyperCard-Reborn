/** Small deterministic force-directed layout so the graph is readable without a layout dependency. */
export interface LNode {
  id: number;
  x: number;
  y: number;
}

export function forceLayout(ids: number[], edges: { source: number; target: number }[], width = 1100, height = 700): Record<number, { x: number; y: number }> {
  const n = ids.length;
  const pos: Record<number, { x: number; y: number; vx: number; vy: number }> = {};
  // Deterministic start on a circle (stable between renders).
  ids.forEach((id, i) => {
    const a = (2 * Math.PI * i) / Math.max(n, 1);
    const r = Math.min(width, height) * 0.4;
    pos[id] = { x: width / 2 + r * Math.cos(a), y: height / 2 + r * Math.sin(a), vx: 0, vy: 0 };
  });
  const k = Math.sqrt((width * height) / Math.max(n, 1)) * 0.9;
  const iterations = n > 250 ? 60 : 220;
  for (let it = 0; it < iterations; it++) {
    const cool = 1 - it / iterations;
    for (let i = 0; i < n; i++) {
      const a = pos[ids[i]];
      for (let j = i + 1; j < n; j++) {
        const b = pos[ids[j]];
        let dx = a.x - b.x;
        let dy = a.y - b.y;
        let d2 = dx * dx + dy * dy;
        if (d2 < 0.01) {
          dx = 0.1 * (i - j);
          dy = 0.1;
          d2 = dx * dx + dy * dy;
        }
        const d = Math.sqrt(d2);
        const f = (k * k) / d;
        a.vx += (dx / d) * f;
        a.vy += (dy / d) * f;
        b.vx -= (dx / d) * f;
        b.vy -= (dy / d) * f;
      }
    }
    for (const e of edges) {
      const a = pos[e.source];
      const b = pos[e.target];
      if (!a || !b) continue;
      const dx = a.x - b.x;
      const dy = a.y - b.y;
      const d = Math.sqrt(dx * dx + dy * dy) || 1;
      const f = (d * d) / k;
      a.vx -= (dx / d) * f;
      a.vy -= (dy / d) * f;
      b.vx += (dx / d) * f;
      b.vy += (dy / d) * f;
    }
    for (const id of ids) {
      const p = pos[id];
      p.vx += (width / 2 - p.x) * 0.02; // weak gravity keeps components together
      p.vy += (height / 2 - p.y) * 0.02;
      const speed = Math.sqrt(p.vx * p.vx + p.vy * p.vy) || 1;
      const step = Math.min(speed, 60 * cool + 2);
      p.x += (p.vx / speed) * step;
      p.y += (p.vy / speed) * step;
      p.vx = 0;
      p.vy = 0;
    }
  }
  const out: Record<number, { x: number; y: number }> = {};
  for (const id of ids) out[id] = { x: pos[id].x, y: pos[id].y };
  return out;
}
