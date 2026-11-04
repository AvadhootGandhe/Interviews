import assert from "node:assert/strict";
import { test } from "node:test";
import {
  BASELINE_READY_MS, CLIP_HOLD_MS, CLIP_PEAK, HOLD_MS, JUMP_DB, JUMP_FLOOR_DB, LOUD_DB, LOUD_HOLD_MS, PAUSE_MS, QUIET_DB, SILENT_DB,
  amplitudeFor, displayDb, holdZone, initialLevel, initialWave, initialZone, isSpeaking, jumpedUp, stepLevel, toDb, waveStep, zoneFor,
  type LevelState, type Reading,
} from "./level.ts";

const at = (db: number, peak = 0.3): Reading => ({ rms: 10 ** (db / 20), peak });
const FRAME = 16;
function feed(s: LevelState, ms: number, r: Reading): LevelState {
  const end = s.last + ms;
  for (let t = s.last + FRAME; t <= end; t += FRAME) s = stepLevel(s, r, t);
  return s;
}

test("toDb: zero, tiny, negative and full scale", () => {
  assert.equal(toDb(0), -100);
  assert.equal(toDb(1e-9), -100);
  assert.equal(toDb(-0.5), -100);
  assert.equal(toDb(1), 0);
});

test("zoneFor: exact thresholds", () => {
  assert.equal(zoneFor(QUIET_DB, 0), "good"); // -40 is not "too quiet"
  assert.equal(zoneFor(QUIET_DB - 0.01, 0), "quiet");
  assert.equal(zoneFor(SILENT_DB, 0), "quiet"); // -55 counts as speaking
  assert.equal(zoneFor(SILENT_DB - 0.01, 0), "silent");
  assert.equal(zoneFor(LOUD_DB, 0), "good"); // -9 exactly is still fine
  assert.equal(zoneFor(LOUD_DB + 0.01, 0), "loud");
  assert.equal(zoneFor(-18, 0), "good"); // normal speech average
});

test("zoneFor: clipping peak wins even when quiet or silent", () => {
  assert.equal(zoneFor(-70, CLIP_PEAK), "loud");
  assert.equal(zoneFor(-70, CLIP_PEAK - 0.001), "silent");
  assert.equal(zoneFor(-30, 1.5), "loud");
});

test("holdZone: loud shows after exactly LOUD_HOLD_MS, not before", () => {
  let z = initialZone(0);
  z = holdZone(z, "loud", 0);
  assert.equal(holdZone(z, "loud", LOUD_HOLD_MS - 1).shown, "silent");
  assert.equal(holdZone(z, "loud", LOUD_HOLD_MS).shown, "loud");
});

test("holdZone: other zones need HOLD_MS", () => {
  let z = initialZone(0);
  z = holdZone(z, "good", 10);
  assert.equal(holdZone(z, "good", 10 + HOLD_MS - 1).shown, "silent");
  assert.equal(holdZone(z, "good", 10 + HOLD_MS).shown, "good");
});

test("holdZone: flipping candidates restarts the hold", () => {
  let z = initialZone(0);
  z = holdZone(z, "good", 0);
  z = holdZone(z, "quiet", 200);
  z = holdZone(z, "quiet", 300);
  assert.equal(z.shown, "silent");
  assert.equal(holdZone(z, "quiet", 450).shown, "quiet");
});

test("jumpedUp: needs a trusted baseline, a +15 dB jump and an env above the floor", () => {
  const ready = { base: -30, baseMs: BASELINE_READY_MS };
  assert.equal(jumpedUp(ready, -30 + JUMP_DB), true);
  assert.equal(jumpedUp(ready, -30 + JUMP_DB - 0.01), false);
  assert.equal(jumpedUp({ base: -30, baseMs: BASELINE_READY_MS - 1 }, -10), false);
  assert.equal(jumpedUp({ base: -40, baseMs: BASELINE_READY_MS }, JUMP_FLOOR_DB), false); // at the floor: no
  assert.equal(jumpedUp({ base: -40, baseMs: BASELINE_READY_MS }, JUMP_FLOOR_DB + 0.01), true);
});

test("silence from the start stays silent and never learns a baseline", () => {
  const s = feed(initialLevel(0), 2000, at(-90, 0.001));
  assert.equal(s.zone.shown, "silent");
  assert.equal(s.base, -100);
  assert.equal(s.baseMs, 0);
  assert.equal(displayDb(s, s.last), -100);
});

test("isSpeaking: true up to PAUSE_MS after the last voice, false after", () => {
  let s = stepLevel(initialLevel(0), at(-25), 16);
  assert.equal(isSpeaking(s, 16 + PAUSE_MS), true);
  assert.equal(isSpeaking(s, 16 + PAUSE_MS + 1), false);
  s = feed(s, PAUSE_MS + 200, at(-90, 0.001));
  assert.equal(displayDb(s, s.last), -100);
});

test("one clipping frame keeps 'loud' for CLIP_HOLD_MS then lets go", () => {
  let s = feed(initialLevel(0), 1000, at(-25));
  assert.equal(s.zone.shown, "good");
  s = stepLevel(s, at(-25, 1), s.last + FRAME);
  s = feed(s, LOUD_HOLD_MS + FRAME, at(-25));
  assert.equal(s.zone.shown, "loud");
  s = feed(s, CLIP_HOLD_MS + HOLD_MS + 100, at(-25));
  assert.equal(s.zone.shown, "good");
});

test("a single loud frame does not turn the line red", () => {
  let s = feed(initialLevel(0), 1000, at(-25));
  s = stepLevel(s, at(-3), s.last + FRAME);
  s = feed(s, 400, at(-25));
  assert.equal(s.zone.shown, "good");
});

test("sustained shouting above -9 dBFS turns red within ~150 ms + attack", () => {
  let s = feed(initialLevel(0), 1000, at(-25));
  s = feed(s, LOUD_HOLD_MS + 150, at(-5));
  assert.equal(s.zone.shown, "loud");
});

test("shouting is never learned as the normal level", () => {
  let s = feed(initialLevel(0), 3000, at(-30));
  const base = s.base;
  s = feed(s, 3000, at(-4));
  assert.ok(Math.abs(s.base - base) < 0.5, `base drifted ${base} -> ${s.base}`);
});

test("time going backwards is treated as zero elapsed (no NaN)", () => {
  let s = feed(initialLevel(0), 500, at(-25));
  s = stepLevel(s, at(-25), s.last - 100);
  assert.ok(Number.isFinite(s.env));
  assert.ok(Number.isFinite(s.base));
});

test("NaN reading is treated as silence", () => {
  let s = feed(initialLevel(0), 500, at(-25));
  s = feed(s, 1000, { rms: NaN, peak: NaN });
  assert.equal(s.zone.shown, "silent");
});

test("amplitudeFor: 0 at the silence threshold, 1 at -6 and above, clamped", () => {
  assert.equal(amplitudeFor(SILENT_DB), 0);
  assert.equal(amplitudeFor(-100), 0);
  assert.equal(amplitudeFor(-6), 1);
  assert.equal(amplitudeFor(10), 1);
  assert.ok(amplitudeFor(-30) > amplitudeFor(-40));
});

test("waveStep stays bounded at any loudness", () => {
  let w = initialWave();
  for (let i = 0; i < 500; i++) {
    const r = waveStep(w, i % 2 ? 20 : -200);
    assert.ok(r.y >= -1 && r.y <= 1);
    assert.ok(r.state.phase >= 0 && r.state.phase < 2 * Math.PI);
    w = r.state;
  }
});
