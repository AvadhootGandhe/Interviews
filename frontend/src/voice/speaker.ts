// Plays the interviewer's words in one voice: Deepgram Aura, fetched through our server.
// There is deliberately no second voice. If the audio cannot be fetched (after one retry)
// or played, speak() throws and the interview shows the caption instead, so the voice
// the candidate hears never changes mid-interview.
import { api } from "../api";
import { readerFor, resumeShared, sharedAudioContext, type LevelSource } from "./audio";
import { delayed } from "./delay";
import { heardFraction } from "./reveal";

export interface Speaker {
  speak(text: string): Promise<void>; // resolves when the audio has ended (or was cancelled)
  cancel(): void;
  /** Loudness of the voice while it plays, else null. */
  readonly meter: LevelSource | null;
  /**
   * How much of the current line the listener has heard, 0 to 1, minus `delayMs`
   * (so a caption can trail the voice); null when nothing is playing.
   */
  progress(delayMs?: number): number | null;
}

export const isAutoplayBlocked = (e: unknown): boolean => e instanceof DOMException && e.name === "NotAllowedError";

const FETCH_LIMIT_MS = 20_000; // give up on this line's audio after this long
const RETRY_DELAY_MS = 600; // one retry for a failed fetch (rate limit, network blip)
const STALL_MS = 5_000; // playback that stops moving this long counts as finished
const FALLBACK_LATENCY_S = 0.1; // when the browser cannot say how late its speakers are
const CHARS_PER_SECOND = 15; // speaking-rate estimate until the audio's real length is known

/** Rejects if `p` takes longer than `ms`. */
function within<T>(p: Promise<T>, ms: number): Promise<T> {
  return new Promise<T>((resolve, reject) => {
    const timer = window.setTimeout(() => reject(new Error("voice took too long")), ms);
    p.then(
      (v) => (window.clearTimeout(timer), resolve(v)),
      (e) => (window.clearTimeout(timer), reject(e)),
    );
  });
}

const wait = (ms: number) => new Promise<void>((r) => window.setTimeout(r, ms));

class DeepgramSpeaker implements Speaker {
  private cache = new Map<string, Promise<Blob>>(); // also stops a double fetch in dev StrictMode
  private audio: HTMLAudioElement | null = null;
  private settle: (() => void) | null = null;
  private cancels = 0; // bumped by cancel(), also while the audio is still loading
  private playing: { text: string; started: number } | null = null; // null while loading or idle
  private loading = false;
  private latency = 0; // seconds between "sent to the speakers" and "heard"
  meter: LevelSource | null = null;

  constructor(private fetchAudio: (text: string) => Promise<Blob>) {}

  async speak(text: string): Promise<void> {
    const ticket = this.cancels;
    this.loading = true;
    let blob: Blob;
    try {
      blob = await this.load(text, ticket);
    } catch (e) {
      if (ticket !== this.cancels) return; // skipped anyway
      throw e;
    } finally {
      this.loading = false;
    }
    if (ticket !== this.cancels) return; // skipped while loading
    const url = URL.createObjectURL(blob);
    const audio = new Audio(url);
    this.audio = audio;
    // Route through Web Audio so the voice line can follow his real loudness. If the
    // context cannot run (no click yet), play directly and the line uses a soft pulse.
    let nodes: AudioNode[] = [];
    if (await resumeShared()) {
      const ctx = sharedAudioContext();
      const source = ctx.createMediaElementSource(audio);
      const analyser = ctx.createAnalyser();
      analyser.fftSize = 1024;
      source.connect(analyser);
      analyser.connect(ctx.destination);
      nodes = [source, analyser];
      // The device's real output delay (Bluetooth can add 0.2-0.3 s).
      this.latency = (ctx.outputLatency || 0) + (ctx.baseLatency || 0) || FALLBACK_LATENCY_S;
      // The analyser hears the audio before the speakers play it: hold the line back by the
      // same delay, so it moves with what the ear hears (as the captions do).
      this.meter = delayed(readerFor(analyser), this.latency * 1000);
    } else {
      this.meter = pulse();
      this.latency = FALLBACK_LATENCY_S;
    }
    let watch = 0;
    try {
      await new Promise<void>((resolve, reject) => {
        // Playback can stall without ever firing "ended" (for example when the audio
        // device switches as the mic opens). Never let that freeze the interview.
        const started = performance.now();
        const ceiling = started + 8000 + text.length * 90; // until the real length is known
        let lastTime = -1;
        let movedAt = started;
        watch = window.setInterval(() => {
          const now = performance.now();
          if (audio.currentTime !== lastTime) {
            lastTime = audio.currentTime;
            movedAt = now;
          } else if (now - movedAt > 1500) {
            void resumeShared(); // try to wake a suspended audio context
          }
          const length = Number.isFinite(audio.duration) ? audio.duration * 1000 : null;
          const limit = length !== null ? Math.min(ceiling, started + length + 4000) : ceiling;
          if (now - movedAt > STALL_MS || now > limit) resolve();
        }, 250);
        this.settle = resolve;
        audio.onplaying = () => {
          if (!this.playing) this.playing = { text, started: performance.now() };
        };
        audio.onended = () => resolve();
        audio.onerror = () => reject(new Error("audio playback failed"));
        audio.play().catch(reject);
      });
    } finally {
      window.clearInterval(watch);
      audio.pause();
      URL.revokeObjectURL(url);
      if (this.audio === audio) this.audio = null;
      this.playing = null;
      this.settle = null;
      this.meter = null;
      nodes.forEach((n) => n.disconnect());
    }
  }

  /** The line's audio, fetched once (cached) and retried once if the fetch fails. */
  private async load(text: string, ticket: number): Promise<Blob> {
    for (let attempt = 0; ; attempt++) {
      let blobPromise = this.cache.get(text);
      if (!blobPromise) {
        blobPromise = this.fetchAudio(text);
        this.cache.set(text, blobPromise);
        blobPromise.catch(() => this.cache.delete(text));
      }
      try {
        return await within(blobPromise, FETCH_LIMIT_MS);
      } catch (e) {
        this.cache.delete(text);
        if (attempt >= 1 || ticket !== this.cancels || isAutoplayBlocked(e)) throw e;
        await wait(RETRY_DELAY_MS);
        if (ticket !== this.cancels) throw e;
      }
    }
  }

  progress(delayMs = 0): number | null {
    if (this.loading) return 0;
    const audio = this.audio;
    if (!audio) return null;
    if (!this.playing) return 0; // fetched, not yet audible
    if (Number.isFinite(audio.duration) && audio.duration > 0) {
      return heardFraction(audio.currentTime, audio.duration, this.latency, delayMs);
    }
    // Length not known yet: estimate it from the text.
    const elapsed = (performance.now() - this.playing.started) / 1000 - this.latency - delayMs / 1000;
    return Math.min(0.95, Math.max(0, (elapsed * CHARS_PER_SECOND) / Math.max(1, this.playing.text.length)));
  }

  cancel(): void {
    this.cancels++;
    this.audio?.pause();
    this.settle?.();
  }
}

/** A speech-like loudness for voices we cannot analyse (syllable-rate pulses). */
function pulse(): LevelSource {
  const start = performance.now();
  return {
    read() {
      const t = (performance.now() - start) / 1000;
      const syllable = Math.max(0, Math.sin(t * 2 * Math.PI * 3.6)) ** 1.5;
      const phrase = 0.6 + 0.4 * Math.sin(t * 2 * Math.PI * 0.45);
      return { rms: 0.08 * syllable * phrase, peak: 0.3 };
    },
  };
}

export function makeSpeaker(sessionId: string): Speaker {
  return new DeepgramSpeaker((text) => api.voiceSpeak(sessionId, text));
}
