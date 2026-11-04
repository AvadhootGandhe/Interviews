import assert from "node:assert/strict";
import { test } from "node:test";
import {
  CLIP_PEAK, amplitudeFor, initialLevel, initialWave, stepLevel, toDb, waveStep, zoneFor, type LevelState, type Reading, type Zone,
} from "./level.ts";

const FRAME = 16; // ms, about 60 frames a second
const at = (db: number, peak = 0.3): Reading => ({ rms: 10 ** (db / 20), peak });

/** Feed one reading per frame for `ms`; returns the state and every zone shown on the way. */
function play(s: LevelState, ms: number, readingAt: (t: number) => Reading) {
  const shown: Zone[] = [];
  const start = s.last;
  for (let t = start + FRAME; t <= start + ms; t += FRAME) {
    s = stepLevel(s, readingAt(t - start), t);
    if (shown.at(-1) !== s.zone.shown) shown.push(s.zone.shown);
  }
  return { s, shown };
}

// Speech-like: 150 ms syllable at `db`, then 100 ms near-silence between words.
const speech = (db: number) => (t: number) => (t % 250 < 150 ? at(db) : at(-85, 0.001));

test("dB conversion", () => {
  assert.equal(Math.round(toDb(1)), 0);
  assert.equal(Math.round(toDb(0.1)), -20);
  assert.equal(toDb(0), -100);
});

test("zone boundaries", () => {
  assert.equal(zoneFor(-70, 0.01), "silent");
  assert.equal(zoneFor(-50, 0.05), "quiet");
  assert.equal(zoneFor(-30, 0.3), "good");
  assert.equal(zoneFor(-8, 0.9), "loud");
  assert.equal(zoneFor(-25, 0.99), "loud"); // clipping
});

test("choppy normal speech settles on green and stays there", () => {
  const { s, shown } = play(initialLevel(0), 3000, speech(-24));
  assert.equal(s.zone.shown, "good");
  assert.deepEqual(shown, ["silent", "good"]); // no flicker through other colours
});

test("choppy quiet speech shows yellow", () => {
  assert.equal(play(initialLevel(0), 3000, speech(-49)).s.zone.shown, "quiet");
});

test("loud speech shows red", () => {
  assert.equal(play(initialLevel(0), 3000, speech(-8)).s.zone.shown, "loud");
});

test("one clipping peak flashes red, then green returns", () => {
  let { s } = play(initialLevel(0), 2000, speech(-24));
  ({ s } = play(s, 50, () => at(-24, CLIP_PEAK)));
  const flash = play(s, 400, speech(-24));
  assert.equal(flash.s.zone.shown, "loud");
  assert.equal(play(flash.s, 2000, speech(-24)).s.zone.shown, "good");
});

test("a short gap between words keeps the colour", () => {
  let { s } = play(initialLevel(0), 2000, speech(-24));
  const gap = play(s, 200, () => at(-90, 0.001));
  assert.ok(!gap.shown.includes("quiet") && !gap.shown.includes("silent"));
  ({ s } = play(gap.s, 1000, speech(-24)));
  assert.equal(s.zone.shown, "good");
});

test("a real pause turns grey, never yellow on the way down", () => {
  const { s } = play(initialLevel(0), 2000, speech(-24));
  const pause = play(s, 1500, () => at(-90, 0.001));
  assert.equal(pause.s.zone.shown, "silent");
  assert.ok(!pause.shown.includes("quiet"));
});

test("after a pause, quieter speech shows yellow straight away (no stale green or red)", () => {
  let { s } = play(initialLevel(0), 3000, speech(-8)); // loud
  ({ s } = play(s, 1500, () => at(-90, 0.001))); // pause
  const resumed = play(s, 2000, speech(-49));
  assert.equal(resumed.s.zone.shown, "quiet");
  assert.deepEqual(resumed.shown, ["silent", "quiet"]);
});

function wave(db: number, frames = 120) {
  let w = initialWave();
  let maxY = 0;
  let travel = 0;
  for (let i = 0; i < frames; i++) {
    const before = w.phase;
    const next = waveStep(w, db);
    w = next.state;
    maxY = Math.max(maxY, Math.abs(next.y));
    travel += (w.phase - before + 2 * Math.PI) % (2 * Math.PI);
  }
  return { maxY, travel };
}

test("quieter voices give smaller, slower waves; silence is flat", () => {
  const quiet = wave(-48);
  const good = wave(-25);
  const loud = wave(-6);
  assert.ok(quiet.maxY < good.maxY && good.maxY < loud.maxY);
  assert.ok(quiet.travel < good.travel && good.travel < loud.travel);
  assert.equal(wave(-90).maxY, 0);
});

/** Time (ms) until `zone` is shown, or -1 if it never is within `ms`. */
function timeTo(s: LevelState, zone: Zone, ms: number, readingAt: (t: number) => Reading) {
  const start = s.last;
  for (let t = start + FRAME; t <= start + ms; t += FRAME) {
    s = stepLevel(s, readingAt(t - start), t);
    if (s.zone.shown === zone) return { ms: t - start, s };
  }
  return { ms: -1, s };
}

test("normal and emphatic speech at the usual -18..-12 dBFS stays green", () => {
  // Typical call level, then louder emphasis (+8 dB): neither is shouting.
  const normal = play(initialLevel(0), 4000, speech(-18));
  assert.equal(normal.s.zone.shown, "good");
  const emphatic = play(normal.s, 3000, speech(-12));
  assert.equal(emphatic.s.zone.shown, "good");
  assert.ok(!normal.shown.includes("loud") && !emphatic.shown.includes("loud"));
});

test("a sudden shout turns red within 300 ms", () => {
  const { s } = play(initialLevel(0), 3000, speech(-20));
  assert.equal(s.zone.shown, "good");
  const shout = timeTo(s, "loud", 1000, speech(-6));
  assert.ok(shout.ms > 0 && shout.ms <= 300, `red after ${shout.ms} ms`);
});

test("a shout is judged against the speaker's own level (quiet mic gain)", () => {
  // Low-gain mic: normal talk measures -34, a shout only -16 (never past the absolute line).
  const { s } = play(initialLevel(0), 3000, speech(-34));
  assert.equal(s.zone.shown, "good");
  const shout = timeTo(s, "loud", 1000, speech(-16));
  // A little slower than an absolute shout: the level has further to climb on a quiet mic.
  assert.ok(shout.ms > 0 && shout.ms <= 400, `red after ${shout.ms} ms`);
});

test("going from quiet to normal speech is not mistaken for shouting", () => {
  const { s } = play(initialLevel(0), 3000, speech(-46));
  assert.equal(s.zone.shown, "quiet");
  const normal = play(s, 3000, speech(-28));
  assert.equal(normal.s.zone.shown, "good");
  assert.ok(!normal.shown.includes("loud"));
});

test("after a shout, calm speech returns to green within about a second", () => {
  let { s } = play(initialLevel(0), 3000, speech(-26));
  ({ s } = play(s, 1500, speech(-10)));
  assert.equal(s.zone.shown, "loud");
  const calm = timeTo(s, "good", 2000, speech(-26));
  assert.ok(calm.ms > 0 && calm.ms <= 1200, `green after ${calm.ms} ms`);
});

test("a long shout never becomes the new normal", () => {
  let { s } = play(initialLevel(0), 3000, speech(-30));
  ({ s } = play(s, 10000, speech(-12)));
  assert.equal(s.zone.shown, "loud");
});

test("pauses inside a shout do not drop it to green; a real pause goes grey", () => {
  let { s } = play(initialLevel(0), 3000, speech(-26));
  ({ s } = play(s, 1000, speech(-10)));
  const gap = play(s, 200, () => at(-90, 0.001));
  assert.ok(!gap.shown.includes("good"));
  assert.equal(play(gap.s, 1500, () => at(-90, 0.001)).s.zone.shown, "silent");
});

test("only a peak that hits full scale (clipping) counts as too loud", () => {
  const { s } = play(initialLevel(0), 2000, speech(-26));
  assert.equal(timeTo(s, "loud", 400, () => at(-26, 0.92)).ms, -1); // high but clean peak
  assert.ok(timeTo(s, "loud", 400, () => at(-26, 0.995)).ms > 0);
});

test("line height follows loudness clearly: quiet < normal < shout", () => {
  const quiet = amplitudeFor(-46), normal = amplitudeFor(-26), shout = amplitudeFor(-10);
  assert.ok(normal - quiet > 0.25 && shout - normal > 0.25, `${quiet} ${normal} ${shout}`);
  assert.equal(amplitudeFor(-70), 0);
  assert.equal(amplitudeFor(-3), 1);
});
