import assert from "node:assert/strict";
import { test } from "node:test";
import { heardFraction, leadFraction, shownCount, timeline, words } from "./reveal.ts";

test("heardFraction: start and end of the clip", () => {
  assert.equal(heardFraction(0, 4, 0, 0), 0);
  assert.equal(heardFraction(4, 4, 0, 0), 1);
  assert.equal(heardFraction(2, 4, 0, 0), 0.5);
});

test("heardFraction: zero, negative and NaN duration give 0", () => {
  assert.equal(heardFraction(1, 0, 0, 0), 0);
  assert.equal(heardFraction(1, -3, 0, 0), 0);
  assert.equal(heardFraction(1, NaN, 0, 0), 0);
});

test("heardFraction: Infinity duration (metadata not loaded) gives 0, not NaN", () => {
  assert.equal(heardFraction(1, Infinity, 0, 0), 0);
});

test("heardFraction: negative currentTime clamps to 0", () => {
  assert.equal(heardFraction(-5, 4, 0, 0), 0);
});

test("heardFraction: past the end clamps to 1", () => {
  assert.equal(heardFraction(10, 4, 0, 0), 1);
});

test("heardFraction: latency plus delay longer than the clip stays at 0 until heard", () => {
  assert.equal(heardFraction(1, 1, 2, 300), 0);
  assert.ok(Math.abs(heardFraction(0.5, 0.5, 0.1, 300) - 0.2) < 1e-9);
});

test("heardFraction: negative latency never pushes past 1", () => {
  assert.equal(heardFraction(4, 4, -1, 0), 1);
});

test("heardFraction: NaN currentTime returns a number in 0..1", { todo: "BUG: reveal.ts:67 returns NaN for NaN currentTime (Math.max/min pass NaN through)" }, () => {
  const f = heardFraction(NaN, 4, 0, 0);
  assert.ok(f >= 0 && f <= 1, `got ${f}`);
});

test("shownCount: NaN fraction shows nothing rather than throwing", () => {
  const t = timeline(words("one two three"));
  assert.equal(shownCount(t, NaN), 0);
});

test("empty text: no words, empty timeline, nothing to show", () => {
  assert.deepEqual(words("   \n\t "), []);
  assert.deepEqual(timeline([]), []);
  assert.equal(shownCount([], 0.5), 0);
  assert.equal(shownCount([], 1), 0);
});

test("single word starts at 0 and shows as soon as audible", () => {
  const t = timeline(["Hi."]);
  assert.deepEqual(t, [0]);
  assert.equal(shownCount(t, 0.0001), 1);
});

test("negative fraction and huge lead stay in range", () => {
  const t = timeline(words("a b c d"));
  assert.equal(shownCount(t, -1), 0);
  assert.equal(shownCount(t, 0.1, 5), t.length);
  assert.equal(shownCount(t, 0.5, -5), 0);
});

test("timeline is increasing and inside [0, 1)", () => {
  const t = timeline(words("Wait... what? Yes; ok, \"done.\" (fine)"));
  for (let i = 1; i < t.length; i++) assert.ok(t[i] > t[i - 1]);
  assert.ok(t.at(-1)! < 1);
});

test("punctuation-only and emoji words still get a minimum beat", () => {
  const t = timeline(["—", "🙂", "ok"]);
  assert.equal(t.length, 3);
  assert.ok(t[1] > t[0] && t[2] > t[1]);
});

test("leadFraction: empty or short text uses a 1 s minimum clip", () => {
  assert.equal(leadFraction(300, ""), 0.3);
  assert.equal(leadFraction(-300, "hi"), -0.3);
  assert.equal(leadFraction(0, "x".repeat(300)), 0);
});
