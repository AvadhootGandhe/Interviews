import assert from "node:assert/strict";
import { test } from "node:test";
import { linesOf, pageOf, pagesFromLines } from "./pages.ts";

test("empty text: no lines, no pages, page 0", () => {
  assert.deepEqual(linesOf([]), []);
  assert.deepEqual(pagesFromLines([], 3), []);
  assert.equal(pageOf([], 0), 0);
  assert.equal(pageOf([], 5), 0);
});

test("one very long word is one line and one page", () => {
  const lines = linesOf([0]);
  assert.deepEqual(lines, [0]);
  assert.deepEqual(pagesFromLines(lines, 3), [[0, 1]]);
  assert.equal(pageOf([[0, 1]], 0), 0);
});

test("exactly 3 lines fit on one page; a 4th line starts a new page", () => {
  const three = linesOf([0, 0, 36, 36, 72]);
  assert.deepEqual(pagesFromLines(three, 3), [[0, 5]]);
  const four = linesOf([0, 0, 36, 36, 72, 108]);
  assert.deepEqual(pagesFromLines(four, 3), [[0, 5], [5, 6]]);
});

test("sub-pixel jitter within tolerance stays on the same line", () => {
  assert.deepEqual(linesOf([10, 11.5, 12, 9]), [0, 0, 0, 0]);
  assert.deepEqual(linesOf([10, 12.01]), [0, 1]);
});

test("fractional perPage is floored; negative behaves like 1", () => {
  const lines = [0, 1, 2, 3];
  assert.deepEqual(pagesFromLines(lines, 2.9), pagesFromLines(lines, 2));
  assert.deepEqual(pagesFromLines(lines, -4), [[0, 1], [1, 2], [2, 3], [3, 4]]);
});

test("NaN perPage falls back to one line per page", { todo: "BUG: pages.ts:22 Math.max(1, NaN) is NaN, so every word becomes its own page" }, () => {
  assert.deepEqual(pagesFromLines([0, 0, 1], NaN), [[0, 2], [2, 3]]);
});

test("pages cover every word exactly once", () => {
  const lines = linesOf([0, 0, 0, 30, 30, 60, 90, 90, 120, 150, 180]);
  const pages = pagesFromLines(lines, 3);
  assert.equal(pages[0][0], 0);
  assert.equal(pages.at(-1)![1], lines.length);
  for (let i = 1; i < pages.length; i++) assert.equal(pages[i][0], pages[i - 1][1]);
});

test("pageOf clamps out-of-range indexes", () => {
  const pages: [number, number][] = [[0, 3], [3, 5]];
  assert.equal(pageOf(pages, -1), 0);
  assert.equal(pageOf(pages, 99), 1);
  assert.equal(pageOf(pages, 3), 1);
  assert.equal(pageOf(pages, 2), 0);
});
