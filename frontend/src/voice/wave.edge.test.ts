import assert from "node:assert/strict";
import { test } from "node:test";
import { LAYERS, blendFor, breath, curveY, edge, hexToRgb, mixRgb, smoothAmp, stepMotion } from "./wave.ts";

test("edge: 1 at centre, 0 at and beyond both edges", () => {
  assert.equal(edge(0), 1);
  assert.equal(edge(1), 0);
  assert.equal(edge(-1), 0);
  assert.equal(edge(2), 0);
});

test("curveY is 0 at the edges and with zero amplitude", () => {
  for (const l of LAYERS) {
    assert.equal(Math.abs(curveY(1, 1, 3, l)), 0);
    assert.equal(Math.abs(curveY(-1, 1, 3, l)), 0);
    assert.equal(Math.abs(curveY(0.3, 0, 3, l)), 0);
  }
});

test("smoothAmp: zero dt keeps value, huge dt reaches target, no overshoot", () => {
  assert.equal(smoothAmp(0.2, 1, 0), 0.2);
  assert.ok(Math.abs(smoothAmp(0.2, 1, 1e6) - 1) < 1e-9);
  for (const dt of [1, 16, 100, 1000]) {
    const up = smoothAmp(0, 1, dt);
    const down = smoothAmp(1, 0, dt);
    assert.ok(up >= 0 && up <= 1 && down >= 0 && down <= 1);
  }
});

test("stepMotion: still keeps phase; zero dt changes nothing", () => {
  const m = { amp: 0.4, phase: 1 };
  assert.equal(stepMotion(m, 1, 100, true).phase, 1);
  assert.deepEqual(stepMotion(m, 1, 0), m);
});

test("breath never reaches zero and stays under the base", () => {
  for (let t = 0; t < 10_000; t += 37) {
    const b = breath(t);
    assert.ok(b > 0 && b <= 0.05 + 1e-12);
  }
  assert.equal(breath(0, 0), 0);
});

test("hexToRgb: 3 and 6 digit, with spaces, hash optional, alpha ignored", () => {
  assert.deepEqual(hexToRgb("#fff"), [255, 255, 255]);
  assert.deepEqual(hexToRgb("  #8ecdf7 "), [0x8e, 0xcd, 0xf7]);
  assert.deepEqual(hexToRgb("000000"), [0, 0, 0]);
  assert.deepEqual(hexToRgb("#0a84ffcc"), [0x0a, 0x84, 0xff]);
});

test("hexToRgb: garbage or empty input still gives finite channels", () => {
  for (const bad of ["", "#", "zzzzzz"]) assert.ok(hexToRgb(bad).every(Number.isFinite));
});

test("mixRgb clamps t outside 0..1", () => {
  const a: [number, number, number] = [0, 0, 0];
  const b: [number, number, number] = [100, 200, 50];
  assert.deepEqual(mixRgb(a, b, -1), a);
  assert.deepEqual(mixRgb(a, b, 2), b);
  assert.deepEqual(mixRgb(a, b, 0.5), [50, 100, 25]);
});

test("blendFor: 0 at zero dt, approaches 1 for long frames", () => {
  assert.equal(blendFor(0), 0);
  assert.ok(blendFor(1e5) > 0.999);
  assert.ok(blendFor(250) > 0.9);
});
