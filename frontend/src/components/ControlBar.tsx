// The floating glass control bar: Type, Done and Mic.
// In typing mode it becomes a message field.
import type { Ref } from "react";
import Composer from "./Composer";
import Icon from "./Icon";

export type BarKind = "voice" | "waiting" | "retry" | "tap" | "text";

type Props = {
  kind: BarKind;
  canDone: boolean;
  doneLabel?: string; // what Done does right now, for screen readers
  countdown: number | null; // whole seconds, for screen readers
  onDone: () => void;
  onType: () => void;
  onRetry: () => void;
  onTap: () => void;
  voiceCapable: boolean;
  voiceOn: boolean;
  onMic: () => void; // in voice: turn voice off; in typing: back to voice
  draft: string;
  onDraft: (v: string) => void;
  onSend: () => void;
  sending: boolean;
  inputRef: Ref<HTMLTextAreaElement | null>;
};

export default function ControlBar(p: Props) {
  if (p.kind === "text") {
    return (
      <div className="bar bar--text">
        {p.voiceCapable && (
          <button type="button" className="round round--quiet" onClick={p.onMic} aria-label="Answer with your voice">
            <Icon name="mic" />
          </button>
        )}
        <Composer ref={p.inputRef} value={p.draft} onChange={p.onDraft} onSend={p.onSend} disabled={p.sending} />
      </div>
    );
  }

  if (p.kind === "tap") {
    return (
      <div className="bar">
        <button type="button" className="pill pill--primary" onClick={p.onTap}>
          Continue with voice
        </button>
      </div>
    );
  }

  const waiting = p.kind === "waiting";
  return (
    <div className="bar">
      <button type="button" className="round round--quiet" onClick={p.onType} disabled={waiting} aria-label="Type instead">
        <Icon name="keyboard" />
      </button>

      {p.kind === "retry" ? (
        <button type="button" className="pill pill--primary" onClick={p.onRetry}>
          Send again
        </button>
      ) : (
        <button
          type="button"
          className="done"
          onClick={p.onDone}
          disabled={waiting || !p.canDone}
          aria-label={p.doneLabel ?? "Done, send my answer"}
        >
          <span className="done__face">
            <Icon name="check" size={26} />
          </span>
        </button>
      )}
      {p.countdown !== null && <span className="sr-only" role="status">Sending in {p.countdown} seconds</span>}

      <button
        type="button"
        className="round round--quiet"
        onClick={p.onMic}
        aria-pressed={p.voiceOn}
        aria-label={p.voiceOn ? "Turn voice off" : "Turn voice on"}
      >
        <Icon name={p.voiceOn ? "mic" : "micSlash"} />
      </button>
    </div>
  );
}
