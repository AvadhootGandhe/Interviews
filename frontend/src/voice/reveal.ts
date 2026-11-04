// Word timing for the interviewer's caption. Deepgram Aura returns audio only (no word
// timestamps), so each word's start is estimated from its length plus short pauses after
// punctuation, then laid over the audio's real playback position (0 to 1).

const MIN_WEIGHT = 3; // short words ("a", "I") still take a beat to say
const PAUSE_SOFT = 3; // after , ; :
const PAUSE_HARD = 6; // after . ? !

export function words(text: string): string[] {
  return text.split(/\s+/).filter(Boolean);
}

function weight(word: string): number {
  const letters = word.replace(/[^\p{L}\p{N}]/gu, "").length;
  return Math.max(MIN_WEIGHT, letters);
}

function pauseAfter(word: string): number {
  if (/[.?!]["')\]]*$/.test(word)) return PAUSE_HARD;
  if (/[,;:]["')\]]*$/.test(word)) return PAUSE_SOFT;
  return 0;
}

/** Fraction (0 to 1) of the line at which each word starts. */
export function timeline(list: string[]): number[] {
  if (!list.length) return [];
  // The last word's own pause is the trailing silence of the clip, so it counts too.
  const total = list.reduce((sum, w) => sum + weight(w) + pauseAfter(w), 0);
  const starts: number[] = [];
  let at = 0;
  for (const w of list) {
    starts.push(at / total);
    at += weight(w) + pauseAfter(w);
  }
  return starts;
}

/**
 * How many words to show at this playback fraction. `lead` is a fraction of the line:
 * positive shows each word early, negative shows it late (the caption trails the voice).
 * The end of the clip always shows every word.
 */
export function shownCount(starts: number[], fraction: number, lead = 0): number {
  if (fraction <= 0) return 0; // not audible yet
  if (fraction >= 1) return starts.length;
  const at = fraction + lead;
  let n = 0;
  while (n < starts.length && starts[n] <= at) n++;
  return n;
}

/** A lead (or, negative, a delay) in ms as a fraction of a clip of estimated length. */
export function leadFraction(leadMs: number, text: string, charsPerSecond = 15): number {
  const seconds = Math.max(1, text.length / charsPerSecond);
  return leadMs / 1000 / seconds;
}

/**
 * How far into the clip the listener has *heard*, 0 to 1, minus a caption delay.
 * `currentTime` is what the browser has sent to the speakers; the sound reaches the ear
 * `latencySec` later (more on Bluetooth). Both that and the delay are in real seconds,
 * measured against the clip's real duration, so the caption trails the voice reliably.
 */
export function heardFraction(currentTime: number, duration: number, latencySec: number, delayMs: number): number {
  if (!(duration > 0)) return 0;
  const heard = currentTime - latencySec - delayMs / 1000;
  return Math.min(1, Math.max(0, heard / duration));
}
