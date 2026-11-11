// Holds a level reading back by a fixed delay, so the voice line moves with what
// the ear hears rather than what the analyser sees (it runs ahead of the speakers).
// Pure apart from the clock, which is injected for tests.

import type { LevelSource } from "./audio";

type Reading = { rms: number; peak: number };

export function delayed(source: LevelSource, delayMs: number, now: () => number = () => performance.now()): LevelSource {
  if (!(delayMs > 0)) return source;
  const queue: { t: number; r: Reading }[] = [];
  let out: Reading = { rms: 0, peak: 0 };
  return {
    read() {
      const t = now();
      queue.push({ t, r: source.read() });
      while (queue.length && queue[0].t <= t - delayMs) out = queue.shift()!.r;
      return out;
    },
  };
}
