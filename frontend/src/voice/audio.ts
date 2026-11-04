// Shared Web Audio helpers: one context for playback analysis, and a level reader.

export type LevelSource = { read(): { rms: number; peak: number } };

export const SILENT_SOURCE: LevelSource = { read: () => ({ rms: 0, peak: 0 }) };

let shared: AudioContext | null = null;

export function sharedAudioContext(): AudioContext {
  if (!shared) {
    const Ctx = window.AudioContext ?? (window as unknown as { webkitAudioContext: typeof AudioContext }).webkitAudioContext;
    shared = new Ctx();
  }
  return shared;
}

/** Resume the shared context, but never wait more than `ms` (it can stay suspended forever without a click). */
export async function resumeShared(ms = 300): Promise<boolean> {
  const ctx = sharedAudioContext();
  if (ctx.state === "running") return true;
  await Promise.race([ctx.resume().catch(() => {}), new Promise((r) => setTimeout(r, ms))]);
  return (ctx.state as AudioContextState) === "running"; // it may have changed while we waited
}

/** RMS and peak of whatever flows through `analyser` right now. */
export function readerFor(analyser: AnalyserNode): LevelSource {
  const buf = new Float32Array(analyser.fftSize);
  return {
    read() {
      analyser.getFloatTimeDomainData(buf);
      let sum = 0;
      let peak = 0;
      for (const v of buf) {
        sum += v * v;
        const a = Math.abs(v);
        if (a > peak) peak = a;
      }
      return { rms: Math.sqrt(sum / buf.length), peak };
    },
  };
}
