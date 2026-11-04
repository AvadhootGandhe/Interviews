import { readerFor, sharedAudioContext, type LevelSource } from "./audio";

// The microphone, plus small audio helpers. The stream is acquired once and its
// track stays disabled (silent, nothing captured) until it is the candidate's turn.

let stream: MediaStream | null = null;
let pending: Promise<MediaStream> | null = null;

export const micSupported = (): boolean =>
  typeof navigator !== "undefined" &&
  !!navigator.mediaDevices?.getUserMedia &&
  typeof MediaRecorder !== "undefined" &&
  typeof WebSocket !== "undefined";

export function acquireMic(): Promise<MediaStream> {
  if (stream?.active) return Promise.resolve(stream);
  pending ??= navigator.mediaDevices
    .getUserMedia(// Automatic gain control is off: it would boost quiet voices and hide the real level.
    { audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: false } })
    .then((s) => {
      s.getAudioTracks().forEach((t) => (t.enabled = false)); // closed until it is their turn
      stream = s;
      return s;
    })
    .finally(() => {
      pending = null;
    });
  return pending;
}

export function setMicOpen(open: boolean): void {
  stream?.getAudioTracks().forEach((t) => (t.enabled = open));
}

export function releaseMic(): void {
  stream?.getTracks().forEach((t) => t.stop());
  stream = null;
}

export type Meter = LevelSource & { stop(): void };

/** Pull-based level reader: the caller reads it each animation frame, no timers. */
export function startMeter(media: MediaStream): Meter {
  const Ctx = window.AudioContext ?? (window as unknown as { webkitAudioContext: typeof AudioContext }).webkitAudioContext;
  const ctx = new Ctx();
  void ctx.resume();
  const source = ctx.createMediaStreamSource(media);
  const analyser = ctx.createAnalyser();
  analyser.fftSize = 1024;
  source.connect(analyser); // not connected to the speakers, so no echo
  return {
    ...readerFor(analyser),
    stop() {
      source.disconnect();
      void ctx.close();
    },
  };
}

// An empty WAV, played inside a click so the browser later allows the interviewer's audio.
const SILENT_WAV = "data:audio/wav;base64,UklGRiQAAABXQVZFZm10IBAAAAABAAEAQB8AAEAfAAABAAgAZGF0YQAAAAA=";

export function unlockAudio(): void {
  try {
    void sharedAudioContext().resume(); // inside the click, so the interviewer's voice can play later
  } catch {
    /* ignore */
  }
  try {
    void new Audio(SILENT_WAV).play().catch(() => {});
  } catch {
    /* ignore */
  }
}
