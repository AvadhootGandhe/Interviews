// Layout for the interview path map: one row per node in interview order, indented by depth.
// It stays one column wide, so it fits a phone, and reads top to bottom like the interview did.

export type PathNode = { id: string; label: string; parent: string | null };

export type Placed = { id: string; label: string; depth: number; x: number; y: number };
export type Edge = { from: string; to: string; d: string };
export type PathLayout = { root: { x: number; y: number }; nodes: Placed[]; edges: Edge[]; width: number; height: number };

export const ROW = 44; // px per row
export const INDENT = 28; // px per level
export const MAX_DEPTH = 4; // deeper threads stay at this level so labels keep room
const ROOT_X = 14; // centre of the "You" circle
const CORNER = 12; // radius of the elbow from a parent's line into a child

export function layoutPath(nodes: PathNode[]): PathLayout {
  const root = { x: ROOT_X, y: ROW / 2 };
  const byId = new Map<string, Placed>();
  const placed: Placed[] = [];
  const edges: Edge[] = [];

  nodes.forEach((n, i) => {
    const parent = n.parent ? byId.get(n.parent) : undefined; // only earlier nodes can be parents
    const depth = parent ? Math.min(parent.depth + 1, MAX_DEPTH) : 1;
    const p: Placed = { id: n.id, label: n.label, depth, x: ROOT_X + depth * INDENT, y: ROW / 2 + (i + 1) * ROW };
    byId.set(n.id, p);
    placed.push(p);
    const from = parent ?? root;
    edges.push({ from: parent ? parent.id : "root", to: n.id, d: elbow(from.x, from.y, p.x, p.y) });
  });

  const width = placed.reduce((w, p) => Math.max(w, p.x), root.x) + INDENT;
  return { root, nodes: placed, edges, width, height: (nodes.length + 1) * ROW };
}

/** Down from the parent, then a soft rounded turn into the child. Same x: a straight line. */
export function elbow(px: number, py: number, cx: number, cy: number): string {
  if (cx <= px) return `M ${px} ${py} V ${cy}`;
  const r = Math.min(CORNER, cx - px, cy - py);
  return `M ${px} ${py} V ${cy - r} Q ${px} ${cy} ${px + r} ${cy} H ${cx}`;
}
