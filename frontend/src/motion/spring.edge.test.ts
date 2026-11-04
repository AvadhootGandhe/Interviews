import assert from "node:assert/strict";
import { test } from "node:test";
import { SPRING_DEFAULT, SPRING_DRAWER, atRest, project, rubberband, stepSpring, velocityFrom } from "./spring.ts";

test("zero and negative dt leave the spring untouched", () => {
  const s = { x: 10, v: 5 };
  assert.deepEqual(stepSpring(s, 100, SPRING_DEFAULT, 0), s);
  assert.deepEqual(stepSpring(s, 100, SPRING_DEFAULT, -50), s);
});

test("huge dt (tab was hidden) settles on the target without blowing up", () => {
  for (const p of [SPRING_DEFAULT, SPRING_DRAWER]) {
    const s = stepSpring({ x: 0, v: 0 }, 100, p, 60_000);
    assert.ok(Number.isFinite(s.x) && Number.isFinite(s.v));
    assert.ok(atRest(s, 100), `ended at ${s.x}`);
  }
});

test("already at rest stays at rest", () => {
  let s = { x: 100, v: 0 };
  for (let i = 0; i < 100; i++) s = stepSpring(s, 100, SPRING_DRAWER, 16);
  assert.equal(s.x, 100);
  assert.equal(s.v, 0);
});

test("interrupted mid-flight: retargeting continues from the current position and velocity", () => {
  let s = { x: 0, v: 0 };
  for (let t = 0; t < 100; t += 16) s = stepSpring(s, 100, SPRING_DEFAULT, 16);
  const mid = { ...s };
  assert.ok(mid.x > 0 && mid.x < 100 && mid.v > 0);
  const next = stepSpring(mid, 0, SPRING_DEFAULT, 16);
  assert.ok(Math.abs(next.x - mid.x) < 20, "no jump on retarget");
  for (let t = 0; t < 3000; t += 16) s = stepSpring(s, 0, SPRING_DEFAULT, 16);
  assert.ok(atRest(s, 0));
});

test("same result whether stepped in one big frame or many small ones", () => {
  const one = stepSpring({ x: 0, v: 0 }, 100, SPRING_DEFAULT, 160);
  let many = { x: 0, v: 0 };
  for (let i = 0; i < 40; i++) many = stepSpring(many, 100, SPRING_DEFAULT, 4);
  assert.ok(Math.abs(one.x - many.x) < 1e-6);
});

test("atRest: boundaries are strict", () => {
  assert.equal(atRest({ x: 100.5, v: 0 }, 100), false);
  assert.equal(atRest({ x: 100.49, v: 0 }, 100), true);
  assert.equal(atRest({ x: 100, v: 5 }, 100), false);
  assert.equal(atRest({ x: 100, v: -4.9 }, 100), true);
});

test("project: zero velocity goes nowhere; sign follows velocity", () => {
  assert.equal(project(0), 0);
  assert.ok(project(1000) > 0);
  assert.ok(project(-1000) < 0);
});

test("rubberband: zero overshoot is zero, symmetric, never exceeds the dimension", () => {
  assert.equal(rubberband(0, 500), 0);
  assert.equal(rubberband(-80, 500), -rubberband(80, 500));
  assert.ok(Math.abs(rubberband(1e9, 500)) < 500);
  assert.ok(Math.abs(rubberband(-1e9, 500)) < 500);
});

test("velocityFrom: empty, one sample, same timestamps, all outside window", () => {
  assert.equal(velocityFrom([]), 0);
  assert.equal(velocityFrom([{ t: 0, p: 0 }]), 0);
  assert.equal(velocityFrom([{ t: 5, p: 0 }, { t: 5, p: 50 }]), 0);
  // Only the last sample is inside the window: no velocity, not a stale one.
  assert.equal(velocityFrom([{ t: 0, p: 0 }, { t: 500, p: 100 }]), 0);
});

test("velocityFrom: uses only the last 100 ms", () => {
  const samples = [{ t: 0, p: 0 }, { t: 900, p: 0 }, { t: 950, p: 50 }, { t: 1000, p: 100 }];
  assert.equal(velocityFrom(samples), 1000);
});
