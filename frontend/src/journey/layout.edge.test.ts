import assert from "node:assert/strict";
import { test } from "node:test";
import { INDENT, MAX_DEPTH, ROW, elbow, layoutPath, type PathNode } from "./layout.ts";

test("empty journey: only the root, no nodes or edges", () => {
  const l = layoutPath([]);
  assert.deepEqual(l.nodes, []);
  assert.deepEqual(l.edges, []);
  assert.equal(l.height, ROW);
  assert.equal(l.width, l.root.x + INDENT);
});

test("single node hangs off the root at depth 1", () => {
  const l = layoutPath([{ id: "a", label: "About you", parent: null }]);
  assert.equal(l.nodes.length, 1);
  assert.equal(l.nodes[0].depth, 1);
  assert.equal(l.edges[0].from, "root");
  assert.equal(l.height, 2 * ROW);
});

test("deep nesting is capped at MAX_DEPTH and capped edges are straight lines", () => {
  const nodes: PathNode[] = [];
  for (let i = 0; i < 8; i++) nodes.push({ id: `n${i}`, label: `L${i}`, parent: i ? `n${i - 1}` : null });
  const l = layoutPath(nodes);
  assert.deepEqual(l.nodes.map((n) => n.depth), [1, 2, 3, 4, 4, 4, 4, 4]);
  assert.ok(Math.max(...l.nodes.map((n) => n.depth)) === MAX_DEPTH);
  assert.match(l.edges.at(-1)!.d, /^M [\d.]+ [\d.]+ V [\d.]+$/);
  assert.equal(l.width, Math.max(...l.nodes.map((n) => n.x)) + INDENT);
});

test("orphaned parent id falls back to the root", () => {
  const l = layoutPath([{ id: "a", label: "A", parent: "ghost" }]);
  assert.equal(l.nodes[0].depth, 1);
  assert.equal(l.edges[0].from, "root");
});

test("parent listed after its child is treated as an orphan (only earlier nodes are parents)", () => {
  const l = layoutPath([
    { id: "child", label: "C", parent: "p" },
    { id: "p", label: "P", parent: null },
  ]);
  assert.equal(l.nodes[0].depth, 1);
  assert.equal(l.edges[0].from, "root");
});

test("self-parent does not loop and hangs off the root", () => {
  const l = layoutPath([{ id: "a", label: "A", parent: "a" }]);
  assert.equal(l.nodes[0].depth, 1);
  assert.equal(l.edges[0].from, "root");
});

test("empty-string parent is treated as no parent", () => {
  const l = layoutPath([{ id: "a", label: "A", parent: "" }]);
  assert.equal(l.edges[0].from, "root");
});

test("rows are evenly spaced in input order and every node has exactly one edge", () => {
  const l = layoutPath([
    { id: "a", label: "A", parent: null },
    { id: "b", label: "B", parent: "a" },
    { id: "c", label: "C", parent: null },
  ]);
  assert.deepEqual(l.nodes.map((n) => n.y), [ROW * 1.5, ROW * 2.5, ROW * 3.5]);
  assert.deepEqual(l.edges.map((e) => e.to), ["a", "b", "c"]);
});

test("elbow: corner radius never exceeds the gap", () => {
  assert.equal(elbow(10, 0, 15, 4), "M 10 0 V 0 Q 10 4 14 4 H 15");
  assert.equal(elbow(10, 0, 10, 40), "M 10 0 V 40");
  assert.equal(elbow(20, 0, 10, 40), "M 20 0 V 40");
});
