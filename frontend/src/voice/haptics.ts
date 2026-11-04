// A tiny tap of haptic feedback for meaningful moments only (your turn, answer sent).
// Phones that support the Vibration API feel it; everything else ignores it.
export function tick(ms = 8): void {
  try {
    navigator.vibrate?.(ms);
  } catch {
    /* not supported */
  }
}
