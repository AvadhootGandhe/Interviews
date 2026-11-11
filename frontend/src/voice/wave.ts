// Pure maths for the Siri-style voice line: three layered curves, flat at the screen
// edges and biggest in the middle. No browser APIs, so it is unit-testable.

export type Rgb = [number, number, number];

export type Layer = {
  freq: number; // half-waves across the screen
  drift: number; // direction and relative speed of travel
  opacity: number;
  width: number; // px
  offset: number; // phase offset, radians
  scale: number; // height relative to the front curve
};

/** Back to front: two soft curves behind one solid curve. */
export const LAYERS: Layer[] = [
  { freq: 3.7, drift: 0.5, opacity: 0.2, width: 1.5, offset: 2.6, scale: 0.55 },
  { freq: 2.8, drift: -0.7, opacity: 0.45, width: 2, offset: 1.3, scale: 0.75 },
  { freq: 2.0, drift: 1, opacity: 1, width: 2.5, offset: 0, scale: 1 },
];

export const IDLE_AMP = 0.05; // the gentle "breathing" height when nobody speaks
const RISE_MS = 70;
const FALL_MS = 260;

/** Taper over x in -1..1: 1 in the centre, 0 at both edges. */
export function edge(x: number): number {
  const t = 1 - x * x;
  return t <= 0 ? 0 : t * t;
}

/** Height of one curve at x (-1..1), in -1..1 of the available half-height. */
export function curveY(x: number, amp: number, phase: number, layer: Layer): number {
  return amp * layer.scale * edge(x) * Math.sin(layer.freq * Math.PI * x - phase * layer.drift + layer.offset);
}

/** Travel speed in radians per second: calm when quiet, lively when loud. */
export const phaseSpeed = (amp: number): number => 1.4 + 7 * amp;

/** How the line reacts: rise and fall times (ms) and sideways travel speed. */
export type Feel = { rise: number; fall: number; speed: (amp: number) => number };

/** The candidate's line: quick, so they see their own voice at once. */
export const LIVELY: Feel = { rise: RISE_MS, fall: FALL_MS, speed: phaseSpeed };

/** Alex's line: follows her syllables, not every flicker, and drifts slowly, so it
    moves at the pace of her voice. It nearly stops travelling in her pauses. */
export const CALM: Feel = { rise: 110, fall: 240, speed: (amp) => 0.6 + 2.2 * amp };

/** Silky height: rises with the voice, falls back gently. */
export function smoothAmp(current: number, target: number, dtMs: number, feel: Feel = LIVELY): number {
  const tau = target > current ? feel.rise : feel.fall;
  return current + (target - current) * (1 - Math.exp(-dtMs / tau));
}

export type Motion = { amp: number; phase: number };

export function stepMotion(m: Motion, target: number, dtMs: number, still = false, feel: Feel = LIVELY): Motion {
  const amp = smoothAmp(m.amp, target, dtMs, feel);
  return { amp, phase: still ? m.phase : m.phase + (feel.speed(amp) * dtMs) / 1000 };
}

/** Breathing height for idle moments: never a dead line. */
export const breath = (tMs: number, base = IDLE_AMP): number => base * (0.7 + 0.3 * Math.sin((tMs / 3200) * 2 * Math.PI));

export function hexToRgb(hex: string): Rgb {
  const h = hex.trim().replace("#", "");
  const full = h.length === 3 ? h.split("").map((c) => c + c).join("") : h;
  const n = parseInt(full.slice(0, 6), 16);
  return [(n >> 16) & 255, (n >> 8) & 255, n & 255];
}

export function mixRgb(a: Rgb, b: Rgb, t: number): Rgb {
  const k = Math.min(1, Math.max(0, t));
  return [a[0] + (b[0] - a[0]) * k, a[1] + (b[1] - a[1]) * k, a[2] + (b[2] - a[2]) * k];
}

/** Blend factor per frame so a colour change takes about `ms` to settle. */
export const blendFor = (dtMs: number, ms = 250): number => 1 - Math.exp((-3 * dtMs) / ms);
