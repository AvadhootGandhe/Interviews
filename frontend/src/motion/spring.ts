// Fluid-motion maths in Apple's terms (WWDC "Designing Fluid Interfaces"):
// springs described by damping ratio + response, momentum projection, rubber-banding.
// Pure functions: no DOM, unit-tested.

export type SpringParams = {
  damping: number; // 1 = critically damped (no overshoot); < 1 bounces
  response: number; // seconds; lower = snappier. Not a duration.
};

/** Default for UI: graceful, no overshoot. */
export const SPRING_DEFAULT: SpringParams = { damping: 1, response: 0.35 };
/** Drawers and sheets after a flick: a little bounce, because the gesture carried momentum. */
export const SPRING_DRAWER: SpringParams = { damping: 0.8, response: 0.3 };

export type SpringState = { x: number; v: number }; // position, velocity (units per second)

/** Advance a spring toward `target` by dtMs. Starts from the current value and velocity, so it is always interruptible. */
export function stepSpring(s: SpringState, target: number, p: SpringParams, dtMs: number): SpringState {
  const stiffness = (2 * Math.PI / p.response) ** 2; // mass = 1
  const friction = (4 * Math.PI * p.damping) / p.response;
  let { x, v } = s;
  let left = Math.max(0, dtMs) / 1000;
  while (left > 0) {
    const h = Math.min(left, 0.004); // small substeps keep it stable at any frame rate
    const a = -stiffness * (x - target) - friction * v;
    v += a * h;
    x += v * h;
    left -= h;
  }
  return { x, v };
}

export const atRest = (s: SpringState, target: number, epsilon = 0.5): boolean =>
  Math.abs(s.x - target) < epsilon && Math.abs(s.v) < epsilon * 10;

/** Where a flick will come to rest, like scroll deceleration (Apple's projection). */
export function project(velocity: number, decelerationRate = 0.998): number {
  return ((velocity / 1000) * decelerationRate) / (1 - decelerationRate);
}

/** Soft boundary: the further past the edge, the less the element follows. */
export function rubberband(overshoot: number, dimension: number, constant = 0.55): number {
  return (overshoot * dimension * constant) / (dimension + constant * Math.abs(overshoot));
}

export type Sample = { t: number; p: number }; // time ms, position px

/** Release velocity in px/s from the last ~100 ms of pointer samples. */
export function velocityFrom(samples: Sample[], windowMs = 100): number {
  if (samples.length < 2) return 0;
  const last = samples[samples.length - 1];
  const first = samples.find((s) => last.t - s.t <= windowMs) ?? samples[0];
  const dt = last.t - first.t;
  return dt > 0 ? ((last.p - first.p) / dt) * 1000 : 0;
}
