import assert from "node:assert/strict";
import { test } from "node:test";
import { SPRING_DEFAULT, SPRING_DRAWER, atRest, project, rubberband, stepSpring, velocityFrom } from "./spring.ts";

function run(params: typeof SPRING_DEFAULT, from = 0, to = 100, v = 0, ms = 2000) {
  let s = { x: from, v };
  let max = -Infinity;
  let restAt = -1;
  for (let t = 16; t <= ms; t += 16) {
    s = stepSpring(s, to, params, 16);
    max = Math.max(max, s.x);
    if (restAt < 0 && atRest(s, to)) restAt = t;
  }
  return { s, max, restAt };
}

test("critically damped default never overshoots and settles", () => {
  const r = run(SPRING_DEFAULT);
  assert.ok(r.max <= 100.01, `overshoot ${r.max}`);
  assert.ok(r.restAt > 0 && r.restAt < 1200, `settled at ${r.restAt}`);
});

test("drawer spring overshoots a little, then settles", () => {
  const r = run(SPRING_DRAWER);
  assert.ok(r.max > 100.5 && r.max < 110, `overshoot ${r.max}`);
  assert.ok(Math.abs(r.s.x - 100) < 0.5);
});

test("smaller response is snappier", () => {
  const fast = run({ damping: 1, response: 0.2 });
  const slow = run({ damping: 1, response: 0.6 });
  assert.ok(fast.restAt < slow.restAt);
});

test("interruptible: starting with velocity carries it forward (no brick wall)", () => {
  const still = stepSpring({ x: 50, v: 0 }, 0, SPRING_DEFAULT, 16);
  const moving = stepSpring({ x: 50, v: 2000 }, 0, SPRING_DEFAULT, 16);
  assert.ok(moving.x > still.x); // it keeps travelling the way it was thrown before turning
});

test("frame rate does not change the result much", () => {
  let a = { x: 0, v: 0 };
  let b = { x: 0, v: 0 };
  for (let i = 0; i < 60; i++) a = stepSpring(a, 100, SPRING_DEFAULT, 16);
  for (let i = 0; i < 120; i++) b = stepSpring(b, 100, SPRING_DEFAULT, 8);
  assert.ok(Math.abs(a.x - b.x) < 0.5);
});

test("momentum projection matches Apple's formula", () => {
  assert.equal(Math.round(project(1000)), 499);
  assert.equal(project(0), 0);
  assert.ok(project(-1000) < 0);
});

test("rubber-band resists more the further you pull", () => {
  const d = 400;
  const a = rubberband(50, d);
  const b = rubberband(200, d);
  assert.ok(a < 50 && b < 200 && b > a);
  assert.ok(b / 200 < a / 50);
  assert.ok(rubberband(1e6, d) < d); // never travels past the full dimension
  assert.equal(rubberband(-50, d), -a);
});

test("release velocity from recent pointer samples", () => {
  assert.equal(velocityFrom([]), 0);
  const samples = [{ t: 0, p: 0 }, { t: 50, p: 10 }, { t: 100, p: 60 }, { t: 150, p: 110 }];
  assert.equal(velocityFrom(samples), 1000); // last 100 ms: 100 px in 100 ms
});
