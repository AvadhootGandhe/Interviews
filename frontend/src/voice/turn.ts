// Pure end-of-turn logic. No timers, no browser APIs: callers pass `now` in.
// A turn is "what the candidate has said so far this turn".

export type TurnState = {
  finalText: string; // confirmed by the speech service
  interimText: string; // still being refined
  lastSpeechAt: number | null; // ms timestamp of the last real words, null = nothing said yet
};

export const emptyTurn = (): TurnState => ({ finalText: "", interimText: "", lastSpeechAt: null });

export function joinText(a: string, b: string): string {
  const x = a.trim();
  const y = b.trim();
  return x && y ? `${x} ${y}` : x || y;
}

/** Apply one speech result. Empty results are silence, not speech. */
export function applyResult(s: TurnState, text: string, isFinal: boolean, now: number): TurnState {
  const t = text.trim();
  if (!t) return isFinal ? { ...s, interimText: "" } : s;
  return isFinal
    ? { finalText: joinText(s.finalText, t), interimText: "", lastSpeechAt: now }
    : { ...s, interimText: t, lastSpeechAt: now };
}

export const fullText = (s: TurnState): string => joinText(s.finalText, s.interimText);

/** Milliseconds of silence still to wait before sending, or null if nothing was said. */
export function silenceLeftMs(s: TurnState, now: number, silenceMs: number): number | null {
  if (s.lastSpeechAt === null) return null;
  return Math.max(0, silenceMs - (now - s.lastSpeechAt));
}

export function shouldSend(s: TurnState, now: number, silenceMs: number): boolean {
  return fullText(s) !== "" && silenceLeftMs(s, now, silenceMs) === 0;
}

/** Whole seconds to show in "Sending in N...". Hidden at first so short pauses stay calm. */
export function countdownSeconds(s: TurnState, now: number, silenceMs: number, showAfterMs = 700): number | null {
  const left = silenceLeftMs(s, now, silenceMs);
  if (left === null || left === 0) return null;
  return silenceMs - left >= showAfterMs ? Math.ceil(left / 1000) : null;
}
