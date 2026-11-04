import assert from "node:assert/strict";
import { test } from "node:test";
import { LAYERS, blendFor, breath, curveY, edge, hexToRgb, mixRgb, phaseSpeed, smoothAmp, stepMotion } from "./wave.ts";

test("taper is 1 in the middle, 0 at the edges, symmetric and falling outward", () => {
  assert.equal(edge(0), 1);
  assert.equal(edge(1), 0);
  assert.equal(edge(-1), 0);
  assert.equal(edge(0.4), edge(-0.4));
  assert.ok(edge(0.2) > edge(0.5) && edge(0.5) > edge(0.8));
});

test("every curve is flat at both screen edges whatever the phase", () => {
  for (const layer of LAYERS) {
    for (const phase of [0, 1.1, 7.5, 1234.5]) {
      assert.ok(Math.abs(curveY(-1, 1, phase, layer)) < 1e-12);
      assert.ok(Math.abs(curveY(1, 1, phase, layer)) < 1e-12);
    }
  }
});

test("front curve is the strongest layer", () => {
  const front = LAYERS.at(-1)!;
  assert.equal(front.opacity, 1);
  assert.ok(LAYERS.every((l) => l.scale <= front.scale && l.width <= front.width));
});

test("height rises faster than it falls", () => {
  const up = smoothAmp(0, 1, 50);
  const down = 1 - smoothAmp(1, 0, 50);
  assert.ok(up > down);
  assert.ok(smoothAmp(0.5, 0.5, 100) === 0.5);
});

test("louder means faster travel; still mode never drifts", () => {
  assert.ok(phaseSpeed(0.9) > phaseSpeed(0.1));
  const m = stepMotion({ amp: 0.5, phase: 3 }, 0.8, 16, true);
  assert.equal(m.phase, 3);
  assert.ok(m.amp > 0.5);
});

test("breathing stays small and never reaches zero", () => {
  for (let t = 0; t < 7000; t += 250) {
    const b = breath(t);
    assert.ok(b > 0 && b <= 0.05 + 1e-9);
  }
});

test("colour helpers", () => {
  assert.deepEqual(hexToRgb("#30d158"), [48, 209, 88]);
  assert.deepEqual(hexToRgb("#fff"), [255, 255, 255]);
  assert.deepEqual(mixRgb([0, 0, 0], [100, 200, 50], 0.5), [50, 100, 25]);
  assert.deepEqual(mixRgb([0, 0, 0], [10, 10, 10], 2), [10, 10, 10]);
  assert.ok(blendFor(16) > 0 && blendFor(16) < blendFor(100) && blendFor(1000) > 0.99);
});
