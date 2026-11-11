import { test } from "node:test";
import assert from "node:assert/strict";
import { delayed } from "./delay.ts";
import { CALM, LIVELY, stepMotion } from "./wave.ts";

const clock = () => {
  let t = 0;
  return { now: () => t, set: (v: number) => (t = v) };
};

test("delayed: silent until the delay has passed, then the reading from that long ago", () => {
  const c = clock();
  let level = 0;
  const src = delayed({ read: () => ({ rms: level, peak: level }) }, 200, c.now);
  level = 0.5;
  assert.equal(src.read().rms, 0); // t=0: nothing heard yet
  c.set(100);
  level = 0.9;
  assert.equal(src.read().rms, 0); // still inside the delay
  c.set(200);
  assert.equal(src.read().rms, 0.5); // the t=0 reading reaches the ear now
  c.set(300);
  assert.equal(src.read().rms, 0.9);
});

test("delayed: no delay passes the source through", () => {
  const src = { read: () => ({ rms: 0.3, peak: 0.4 }) };
  assert.equal(delayed(src, 0), src);
  assert.equal(delayed(src, Number.NaN), src);
});

test("delayed: a long gap between reads jumps to the latest due reading", () => {
  const c = clock();
  let level = 0.1;
  const src = delayed({ read: () => ({ rms: level, peak: 0 }) }, 100, c.now);
  src.read();
  c.set(50);
  level = 0.2;
  src.read();
  c.set(5000);
  level = 0.3;
  assert.equal(src.read().rms, 0.2);
});

test("CALM travels slower than LIVELY at every loudness and nearly stops when quiet", () => {
  for (const amp of [0, 0.3, 0.6, 1]) assert.ok(CALM.speed(amp) < LIVELY.speed(amp) / 2);
  assert.ok(CALM.speed(0) < 1);
});

test("CALM ignores a one-frame flicker more than LIVELY", () => {
  const calm = stepMotion({ amp: 0, phase: 0 }, 1, 16, false, CALM).amp;
  const lively = stepMotion({ amp: 0, phase: 0 }, 1, 16, false, LIVELY).amp;
  assert.ok(calm < lively);
});
