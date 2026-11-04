// The interview path: where the conversation went, as a quiet tree of names.
// "You" at the top, each thread a dot on a hairline, derived threads indented under the one
// they came from. Just the map: no scores, no judgement, nothing to tap.
// The drawing is hidden from screen readers; they get the same path as a nested list.
import type { CSSProperties } from "react";
import { useMemo } from "react";
import { layoutPath, ROW, type PathNode } from "../journey/layout";

type Props = { nodes: PathNode[]; name: string };

export default function JourneyGraph({ nodes, name }: Props) {
  const layout = useMemo(() => layoutPath(nodes), [nodes]);
  const initial = name.trim().charAt(0).toUpperCase() || "Y";

  return (
    <div className="journey">
      <div className="journey__canvas" style={{ height: layout.height }} aria-hidden="true">
        <svg className="journey__lines" width={layout.width} height={layout.height}>
          {layout.edges.map((e, i) => (
            <path key={e.to} d={e.d} style={{ "--i": i + 1 } as CSSProperties} />
          ))}
        </svg>
        <div className="journey__row journey__row--root" style={{ top: layout.root.y - ROW / 2 }}>
          <span className="journey__you">{initial}</span>
          <span className="journey__label">You</span>
        </div>
        {layout.nodes.map((n, i) => (
          <div
            key={n.id}
            className={`journey__row${n.depth > 1 ? " journey__row--sub" : ""}`}
            style={{ top: n.y - ROW / 2, left: n.x, "--i": i + 1 } as CSSProperties}
          >
            <span className="journey__dot" />
            <span className="journey__label">{n.label}</span>
          </div>
        ))}
      </div>
      <PathList nodes={nodes} />
    </div>
  );
}

/** The same path for screen readers: branches in order, derived threads nested inside. */
function PathList({ nodes }: { nodes: PathNode[] }) {
  const ids = new Set<string>();
  const children = new Map<string | null, PathNode[]>();
  for (const n of nodes) {
    const parent = n.parent && ids.has(n.parent) ? n.parent : null; // same rule as the layout
    ids.add(n.id);
    children.set(parent, [...(children.get(parent) ?? []), n]);
  }
  const render = (parent: string | null) => {
    const list = children.get(parent);
    if (!list) return null;
    return (
      <ol>
        {list.map((n) => (
          <li key={n.id}>
            {n.label}
            {render(n.id)}
          </li>
        ))}
      </ol>
    );
  };
  return <div className="sr-only">{render(null)}</div>;
}
