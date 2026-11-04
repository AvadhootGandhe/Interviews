import assert from "node:assert/strict";
import { test } from "node:test";
import { INDENT, MAX_DEPTH, ROW, elbow, layoutPath } from "./layout.ts";

const NODES = [
  { id: "intro", label: "About you", parent: null },
  { id: "d1", label: "Internship at Infosys", parent: "intro" },
  { id: "d2", label: "Team conflict", parent: "d1" },
  { id: "b1", label: "Payments project", parent: null },
  { id: "d3", label: "Scaling decision", parent: "b1" },
];

test("rows follow interview order and indent by depth", () => {
  const l = layoutPath(NODES);
  assert.deepEqual(l.nodes.map((n) => n.depth), [1, 2, 3, 1, 2]);
  const ys = l.nodes.map((n) => n.y);
  assert.deepEqual(ys, [...ys].sort((a, b) => a - b));
  assert.equal(ys[1] - ys[0], ROW);
  assert.equal(l.nodes[1].x - l.nodes[0].x, INDENT);
  assert.equal(l.height, (NODES.length + 1) * ROW);
});

test("every node has one edge from its parent, or from the root", () => {
  const l = layoutPath(NODES);
  assert.deepEqual(l.edges.map((e) => [e.from, e.to]), [
    ["root", "intro"], ["intro", "d1"], ["d1", "d2"], ["root", "b1"], ["b1", "d3"],
  ]);
  const intro = l.nodes[0];
  assert.ok(l.edges[0].d.startsWith(`M ${l.root.x} ${l.root.y}`));
  assert.ok(l.edges[0].d.endsWith(`H ${intro.x}`));
});

test("unknown or later parents start a new branch", () => {
  const l = layoutPath([
    { id: "a", label: "A", parent: "later" },
    { id: "later", label: "B", parent: null },
    { id: "c", label: "C", parent: "missing" },
  ]);
  assert.deepEqual(l.nodes.map((n) => n.depth), [1, 1, 1]);
});

test("deep chains stop indenting at the max depth", () => {
  const chain = Array.from({ length: 8 }, (_, i) => ({ id: `n${i}`, label: "x", parent: i ? `n${i - 1}` : null }));
  assert.equal(Math.max(...layoutPath(chain).nodes.map((n) => n.depth)), MAX_DEPTH);
});

test("elbow is straight when there is nothing to turn into", () => {
  assert.equal(elbow(10, 0, 10, 44), "M 10 0 V 44");
  assert.match(elbow(10, 0, 38, 44), /^M 10 0 V 32 Q 10 44 22 44 H 38$/);
});

test("empty path is just the root", () => {
  const l = layoutPath([]);
  assert.equal(l.nodes.length, 0);
  assert.equal(l.height, ROW);
});
