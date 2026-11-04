import assert from "node:assert/strict";
import { test } from "node:test";
import { linesOf, pageOf, pagesFromLines } from "./pages.ts";

test("words are grouped into lines by their top offset", () => {
  assert.deepEqual(linesOf([0, 0, 1, 36, 36, 72]), [0, 0, 0, 1, 1, 2]);
  assert.deepEqual(linesOf([]), []);
});

test("pages hold at most three lines and start on a line boundary", () => {
  const lines = [0, 0, 1, 1, 2, 3, 3, 4, 5, 6];
  assert.deepEqual(pagesFromLines(lines, 3), [[0, 5], [5, 9], [9, 10]]);
  assert.deepEqual(pagesFromLines([0, 0, 1], 3), [[0, 3]]); // fits: one page
  assert.deepEqual(pagesFromLines(lines, 0), pagesFromLines(lines, 1)); // never zero lines
  assert.deepEqual(pagesFromLines([], 3), []);
});

test("every word is on exactly one page, in order", () => {
  const lines = Array.from({ length: 40 }, (_, i) => Math.floor(i / 4));
  const pages = pagesFromLines(lines, 2);
  assert.equal(pages[0][0], 0);
  assert.equal(pages.at(-1)![1], 40);
  pages.slice(1).forEach(([s], k) => assert.equal(s, pages[k][1]));
});

test("pageOf finds the page of a word and clamps outside indexes", () => {
  const pages: [number, number][] = [[0, 5], [5, 9], [9, 10]];
  assert.equal(pageOf(pages, 0), 0);
  assert.equal(pageOf(pages, 6), 1);
  assert.equal(pageOf(pages, 9), 2);
  assert.equal(pageOf(pages, -1), 0);
  assert.equal(pageOf(pages, 99), 2);
  assert.equal(pageOf([], 3), 0);
});
