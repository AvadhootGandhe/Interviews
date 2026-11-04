// Pure voice-level logic for the "heartbeat" line. No browser APIs: callers pass
// readings and timestamps in, so all of it is unit-testable.

export type Zone = "silent" | "quiet" | "good" | "loud";
export type Reading = { rms: number; peak: number }; // both 0..1 of full scale

// Thresholds in dBFS (RMS of a ~21 ms window), from common voice-call/recording guidance
// (Google does not publish Meet's numbers): normal speech averages about -18..-12 dBFS with
// peaks near -6; below about -40 is too quiet; only real clipping (0 dBFS) is distortion.
// So normal and emphatic speech stay green; red means sustained shouting or clipping.
export const SILENT_DB = -55; // below: not speaking
export const QUIET_DB = -40; // below: speaking, but too quiet
export const LOUD_DB = -9; // average above this (held LOUD_HOLD_MS): too loud
export const MAX_DB = -6; // the line reaches full height here
export const CLIP_PEAK = 0.99; // the signal hit full scale: clipping, always too loud
// Mic gain differs a lot between machines, so a shout is also judged against the
// speaker's own normal level: JUMP_DB above it is too loud (if it is not quiet speech).
export const JUMP_DB = 15; // a shout, not emphasis: emphasis is about +6..10 dB
export const JUMP_FLOOR_DB = -18; // relative "loud" never fires below a normal average level
export const BASELINE_MS = 6000; // how slowly the normal level follows the voice
export const BASELINE_READY_MS = 1500; // voiced time before the normal level is trusted
export const HOLD_MS = 250; // a new zone must last this long before it shows...
export const LOUD_HOLD_MS = 150; // ...too loud shows fast, but a single loud syllable does not
// Speech is choppy frame to frame: loud syllables, near-silence between words. So
// "how loud" is averaged only over voiced frames, and "are you talking" is decided
// separately: a pause counts only after PAUSE_MS without voice.
export const ATTACK_MS = 60;
export const RELEASE_MS = 400;
export const PAUSE_MS = 350;
export const CLIP_HOLD_MS = 600; // after a clipping peak, stay "too loud" this long

export const ZONE_LABEL: Record<Zone, string> = {
  silent: "Waiting for you to speak",
  quiet: "A bit quiet, speak up",
  good: "Good level",
  loud: "Too loud, move back a little",
};

export function toDb(rms: number): number {
  return rms <= 1e-8 ? -100 : 20 * Math.log10(rms);
}

export function zoneFor(db: number, peak: number): Zone {
  if (peak >= CLIP_PEAK || db > LOUD_DB) return "loud";
  if (db < SILENT_DB) return "silent";
  if (db < QUIET_DB) return "quiet";
  return "good";
}

export type ZoneState = { shown: Zone; candidate: Zone; since: number };

export const initialZone = (now: number): ZoneState => ({ shown: "silent", candidate: "silent", since: now });

/** Change the shown zone only after the new one has held a moment (no flicker); "loud" sooner. */
export function holdZone(s: ZoneState, z: Zone, now: number): ZoneState {
  if (z === s.shown) return { shown: z, candidate: z, since: now };
  if (z !== s.candidate) return { ...s, candidate: z, since: now };
  if (now - s.since >= (z === "loud" ? LOUD_HOLD_MS : HOLD_MS)) return { shown: z, candidate: z, since: now };
  return s;
}

export type LevelState = {
  env: number; // smoothed loudness of voiced frames, dBFS
  lastVoiced: number; // time of the last frame above the silence threshold
  clipUntil: number;
  base: number; // the speaker's normal (not loud) level, dBFS; -100 until known
  baseMs: number; // voiced time that went into `base`
  zone: ZoneState;
  last: number;
};

export const initialLevel = (now: number): LevelState => ({
  env: -100,
  lastVoiced: Number.NEGATIVE_INFINITY,
  clipUntil: Number.NEGATIVE_INFINITY,
  base: -100,
  baseMs: 0,
  zone: initialZone(now),
  last: now,
});

export const isSpeaking = (s: LevelState, now: number): boolean => now - s.lastVoiced <= PAUSE_MS;

/** Too loud for this speaker: well above their own normal level (once it is known). */
export function jumpedUp(s: Pick<LevelState, "base" | "baseMs">, env: number): boolean {
  return s.baseMs >= BASELINE_READY_MS && env > JUMP_FLOOR_DB && env - s.base >= JUMP_DB;
}

/** One frame: update loudness from voiced frames, catch shouts and clipping, then pick the zone with hold. */
export function stepLevel(s: LevelState, r: Reading, now: number): LevelState {
  const dt = Math.max(0, now - s.last);
  const db = toDb(r.rms);
  let { env, lastVoiced, base, baseMs } = s;
  const voiced = db >= SILENT_DB;
  if (voiced) {
    const tau = db > env ? ATTACK_MS : RELEASE_MS;
    // First voice after a pause: start fresh, do not carry the old loudness over.
    const resumed = !isSpeaking(s, now - dt);
    env = resumed || env <= -99 ? db : env + (db - env) * (1 - Math.exp(-dt / tau));
    lastVoiced = now;
  }
  const clipUntil = r.peak >= CLIP_PEAK ? now + CLIP_HOLD_MS : s.clipUntil;
  const next = { env, lastVoiced, clipUntil, base, baseMs, zone: s.zone, last: now };
  let raw: Zone = "silent";
  if (now < clipUntil) raw = "loud";
  else if (isSpeaking(next, now)) raw = jumpedUp(s, env) ? "loud" : zoneFor(env, 0);
  // Learn the normal level only from normal speech, so a long shout never becomes "normal".
  if (voiced && raw !== "loud" && raw !== "silent") {
    base = base <= -99 ? env : base + (env - base) * (1 - Math.exp(-dt / BASELINE_MS));
    baseMs += dt;
  }
  return { ...next, base, baseMs, zone: holdZone(s.zone, raw, now) };
}

/** Level to draw: the voiced loudness while talking, flat during a pause. */
export const displayDb = (s: LevelState, now: number): number => (isSpeaking(s, now) ? s.env : -100);

export type WaveState = { phase: number; amp: number };
export const initialWave = (): WaveState => ({ phase: 0, amp: 0 });

/** 0 at the silence threshold, 1 at MAX_DB. Close to linear in dB, so a shout is clearly
 *  taller than normal talk and quiet speech is clearly smaller, but still visible. */
export function amplitudeFor(db: number): number {
  return Math.min(1, Math.max(0, (db - SILENT_DB) / (MAX_DB - SILENT_DB))) ** 0.85;
}

/** Phase advance per frame: quiet voices wiggle slowly, loud ones fast. */
export const speedFor = (amp: number): number => 0.12 + 0.5 * amp;

/** Next point of the trace, y in -1..1. Height and speed follow loudness. */
export function waveStep(s: WaveState, db: number): { state: WaveState; y: number } {
  const amp = s.amp + (amplitudeFor(db) - s.amp) * 0.35; // smooth, so the line never jumps
  const phase = (s.phase + speedFor(amp)) % (2 * Math.PI);
  return { state: { phase, amp }, y: amp * Math.sin(phase) };
}
