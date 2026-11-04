import assert from "node:assert/strict";
import { test } from "node:test";
import { leadFraction, shownCount, timeline, words } from "./reveal.ts";

const LINE = "Thanks, that's helpful. Tell me about a time you disagreed with a teammate.";

test("words keep order and punctuation", () => {
  assert.deepEqual(words("  Hi Asha,  tell me.  "), ["Hi", "Asha,", "tell", "me."]);
  assert.deepEqual(words(""), []);
});

test("nothing at the start, everything at the end", () => {
  const t = timeline(words(LINE));
  assert.equal(shownCount(t, 0), 0);
  assert.equal(shownCount(t, 1), t.length);
  assert.equal(t[0], 0);
});

test("counts only grow as the audio plays", () => {
  const t = timeline(words(LINE));
  let last = 0;
  for (let f = 0; f <= 1.0001; f += 0.01) {
    const n = shownCount(t, f);
    assert.ok(n >= last);
    last = n;
  }
  assert.equal(last, t.length);
});

test("punctuation adds a pause before the next word", () => {
  const plain = timeline(["alpha", "beta", "gamma"]);
  const comma = timeline(["alpha,", "beta", "gamma"]);
  const stop = timeline(["alpha.", "beta", "gamma"]);
  const gap = (t: number[]) => t[1] - t[0];
  assert.ok(gap(comma) > gap(plain));
  assert.ok(gap(stop) > gap(comma));
});

test("short words still take a beat", () => {
  const t = timeline(["a", "I", "extraordinary"]);
  assert.ok(t[1] - t[0] > 0.1);
});

test("lead shows words a little early, never much more than its size", () => {
  const list = words(LINE);
  const t = timeline(list);
  const lead = leadFraction(120, LINE);
  const leadMax = leadFraction(150, LINE);
  for (let f = 0.01; f < 1; f += 0.01) {
    const n = shownCount(t, f, lead);
    assert.ok(n >= shownCount(t, f));
    if (n > 0) assert.ok(t[n - 1] <= f + leadMax, `word ${n - 1} shown too early at ${f}`);
  }
});

test("a negative lead delays words: nothing before the delay, every word at the end", () => {
  const LINE2 = "Thanks for sharing that. Tell me about a time you disagreed with a teammate.";
  const t = timeline(words(LINE2));
  const delay = -leadFraction(300, LINE2);
  assert.equal(shownCount(t, -delay * 0.9, delay), 0); // still inside the first 0.3 s
  assert.ok(shownCount(t, -delay * 1.1, delay) >= 1);
  assert.equal(shownCount(t, 1, delay), t.length);
  for (let f = 0.05; f < 1; f += 0.05) {
    const n = shownCount(t, f, delay);
    if (n > 0) assert.ok(t[n - 1] <= f + delay + 1e-9, `word ${n - 1} shown before its delayed time`);
  }
});

test("heard position trails playback by the speakers' delay plus the caption delay", async () => {
  const { heardFraction } = await import("./reveal.ts");
  // 10 s clip, speakers 0.1 s late, caption 0.3 s late: nothing until 0.4 s of playback.
  assert.equal(heardFraction(0.39, 10, 0.1, 300), 0);
  assert.ok(Math.abs(heardFraction(1.4, 10, 0.1, 300) - 0.1) < 1e-9);
  assert.equal(heardFraction(10, 10, 0.1, 300) < 1, true); // the very end is shown when the clip ends
  assert.equal(heardFraction(20, 10, 0.1, 300), 1);
  assert.equal(heardFraction(1, 0, 0.1, 300), 0); // unknown length
});
