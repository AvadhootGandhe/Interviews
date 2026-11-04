import { useNow } from "../hooks";

export const WARN_SECONDS = 8 * 60;

export function secondsLeft(endsAt: number, nowMs: number): number {
  return Math.max(0, Math.round(endsAt - nowMs / 1000));
}

// A small pill: the time left, orange with "Final minutes" near the end.
export default function Timer({ endsAt, finalSeen }: { endsAt: number; finalSeen: boolean }) {
  const remaining = secondsLeft(endsAt, useNow());
  const warn = finalSeen || remaining <= WARN_SECONDS;
  const mm = String(Math.floor(remaining / 60)).padStart(2, "0");
  const ss = String(remaining % 60).padStart(2, "0");
  return (
    <div className={`timer${warn ? " timer--warn" : ""}`} role="timer">
      <span className={warn ? "timer__label" : "sr-only"}>{remaining === 0 ? "Time's up" : warn ? "Final minutes" : "Time left"}</span>
      <span className="timer__value">
        {mm}:{ss}
      </span>
    </div>
  );
}
