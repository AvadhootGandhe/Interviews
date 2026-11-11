import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { ApiError, api } from "../api";
import Captions from "../components/Captions";
import ConfirmDialog from "../components/ConfirmDialog";
import ControlBar, { type BarKind } from "../components/ControlBar";
import Icon from "../components/Icon";
import StarField from "../components/StarField";
import Timer, { secondsLeft } from "../components/Timer";
import TranscriptSheet from "../components/TranscriptSheet";
import Waveform, { type WaveMode } from "../components/Waveform";
import { useNow } from "../hooks";
import { INTERVIEWER, companyShort, levelLabel } from "../labels";
import { newId, type SavedSession } from "../session";
import { ZONE_LABEL, type Zone } from "../voice/level";
import { tick } from "../voice/haptics";
import { acquireMic, micSupported, releaseMic } from "../voice/mic";
import { useVoiceTurns, type Phase } from "../voice/useVoiceTurns";

type Props = {
  session: SavedSession;
  update: (fn: (s: SavedSession) => SavedSession) => void;
  onLeave: () => void;
};

const WAVE_FOR: Partial<Record<Phase, WaveMode>> = { speaking: "interviewer", listening: "you", thinking: "thinking" };
const BAR_FOR: Record<Phase, BarKind> = {
  off: "waiting", speaking: "voice", thinking: "waiting", ended: "waiting", // speaking: Done skips ahead
  listening: "voice", retry: "retry", tap: "tap", text: "text",
};
// Alex's conduct warnings: the second one is the last before the interview ends.
const WARNING_LABEL = ["", "Warning", "Final warning"];

const STATUS_FOR: Record<Phase, string> = {
  off: "", speaking: `${INTERVIEWER} is speaking`, listening: "Your turn", thinking: "Thinking…",
  retry: "Your answer didn't send", tap: "Voice is paused", text: "Type your answer", ended: "Interview complete",
};

export default function Interview({ session, update, onLeave }: Props) {
  const [draft, setDraft] = useState("");
  const [pending, setPending] = useState<string | null>(null); // answer in flight
  const [error, setError] = useState<string | null>(null);
  const [voiceNotice, setVoiceNotice] = useState<string | null>(session.voiceNote ?? null);
  const [sheetOpen, setSheetOpen] = useState(false);
  const [zone, setZone] = useState<Zone>("silent");
  const [leaving, setLeaving] = useState(false);
  const [ending, setEnding] = useState<"ask" | "busy" | null>(null); // "End interview" confirm, then request
  const input = useRef<HTMLTextAreaElement | null>(null);
  const busy = useRef(false);
  const doneOnArrival = useRef(session.done); // a finished interview reopened: no voice replay
  const timeUp = secondsLeft(session.endsAt, useNow()) === 0 && !session.done;

  const voiceCapable = session.voice && micSupported();
  const voiceActive = voiceCapable && session.voiceOn && !doneOnArrival.current;

  const lastInterviewer = useMemo(() => {
    const m = [...session.messages].reverse().find((x) => x.role === "interviewer");
    return m ? { id: m.id, text: m.text, final: !!m.final } : null;
  }, [session.messages]);

  // The whole page is dark while the interview is open (no white flashes on overscroll).
  useEffect(() => {
    document.body.classList.add("is-dark");
    return () => document.body.classList.remove("is-dark");
  }, []);

  const sendAnswer = useCallback(
    async (text: string): Promise<boolean> => {
      if (!text || busy.current) return false;
      busy.current = true;
      tick(); // answer sent
      setPending(text);
      setError(null);
      try {
        const reply = await api.answer(session.sessionId, text);
        update((s) => ({
          ...s,
          endsAt: reply.ends_at,
          done: reply.done,
          warnings: Math.max(s.warnings ?? 0, reply.warning ?? 0),
          endReason: reply.end_reason ?? s.endReason,
          finalSeen: s.finalSeen || reply.is_final_question,
          messages: [
            ...s.messages,
            { id: newId(), role: "candidate", text },
            { id: newId(), role: "interviewer", text: reply.message, final: reply.is_final_question },
          ],
        }));
        return true;
      } catch (e) {
        const err = e as ApiError;
        if (err.status === 409) update((s) => ({ ...s, done: true }));
        else setError(err.message); // the answer is kept, so it can be sent again
        return false;
      } finally {
        busy.current = false;
        setPending(null);
      }
    },
    [session.sessionId, update],
  );

  const voice = useVoiceTurns({
    sessionId: session.sessionId,
    enabled: voiceActive,
    last: lastInterviewer,
    done: session.done,
    onAnswer: sendAnswer,
  });

  const typing = !voiceActive || voice.phase === "text";

  useEffect(() => {
    if (voice.phase === "listening") tick(); // your turn: the mic just opened
    else setZone("silent");
  }, [voice.phase]);

  // Hand the keyboard back after each reply when typing.
  useEffect(() => {
    if (pending === null && !session.done && typing && !sheetOpen) input.current?.focus();
  }, [pending, session.done, typing, sheetOpen]);

  // Release the microphone when leaving the interview.
  useEffect(() => () => releaseMic(), []);

  const send = async () => {
    if (await sendAnswer(draft.trim())) setDraft("");
  };

  const typeInstead = async () => {
    const said = voice.transcript;
    await voice.switchToText();
    if (said) setDraft((d) => d || said); // carry over what was already said
    window.setTimeout(() => {
      const el = input.current;
      if (!el) return;
      el.focus();
      el.setSelectionRange(el.value.length, el.value.length); // keep typing after those words
    }, 0);
  };

  const toggleVoice = async () => {
    if (session.voiceOn) {
      releaseMic();
      update((s) => ({ ...s, voiceOn: false }));
      return;
    }
    try {
      await acquireMic();
      setVoiceNotice(null);
      update((s) => ({ ...s, voiceOn: true, voiceNote: undefined }));
    } catch {
      setVoiceNotice("Microphone access is blocked. Allow it in your browser, then try again.");
    }
  };

  // In typing mode the mic button goes back to voice; otherwise it turns voice on or off.
  const onMic = () => {
    if (voiceActive && voice.phase === "text") voice.resumeMic();
    else void toggleVoice();
  };

  // End now: stop the voice and the mic at once, close it on the server, then show feedback.
  const endNow = async () => {
    setEnding("busy");
    await voice.switchToText();
    releaseMic();
    try {
      const reply = await api.end(session.sessionId);
      update((s) => ({ ...s, done: true, endsAt: reply.ends_at, endReason: reply.end_reason ?? "candidate", view: "report" }));
    } catch (e) {
      setError((e as ApiError).message);
      setEnding(null);
    }
  };

  const finished = session.done && (!voiceActive || ["ended", "tap", "text", "off"].includes(voice.phase));

  const waveMode: WaveMode = finished
    ? "done"
    : voiceActive
      ? (WAVE_FOR[voice.phase] ?? "idle")
      : pending !== null
        ? "thinking"
        : "idle";

  const barKind: BarKind = voiceActive ? BAR_FOR[voice.phase] : "text";

  let status = voiceActive ? STATUS_FOR[voice.phase] : pending !== null ? "Thinking…" : "Type your answer";
  if (finished) status = session.endReason === "conduct" ? "Interview ended" : "Interview complete";
  else if (timeUp && typing) status = "Time's up. Send your final thoughts.";

  const banner = !finished ? (voice.phase === "retry" ? (error ?? voice.notice) : (voice.notice ?? (typing ? error : null) ?? voiceNotice)) : null;

  const warning = !finished ? (WARNING_LABEL[Math.min(session.warnings ?? 0, 2)] ?? "") : "";

  const meta = [companyShort(session.company), session.roleTitle ?? session.role, levelLabel(session.level), session.mode === "resume" ? "Resume" : ""]
    .filter(Boolean)
    .join(" · ");

  return (
    <div className="interview-root theme-dark">
    <div className="stage">
      <StarField />

      <header className="topbar">
        <div className="who">
          {!finished && (
            <button type="button" className="round round--small" onClick={() => setLeaving(true)} aria-label="Leave interview">
              <Icon name="xmark" size={16} />
            </button>
          )}
          <span className="avatar" aria-hidden="true">
            {INTERVIEWER[0]}
          </span>
          <div>
            <h1 className="who__name">
              {INTERVIEWER}
              <span className="who__role">, senior engineer</span>
            </h1>
            <p className="who__meta">{meta}</p>
          </div>
        </div>
        <div className="topbar__tools">
          {warning && (
            <span className="chip chip--warn" aria-hidden="true">
              {warning}
            </span>
          )}
          <span className="sr-only" role="status" aria-live="polite">
            {warning && `${warning} from ${INTERVIEWER}`}
          </span>
          {!finished && (
            <button
              type="button"
              className="chip chip--end"
              onClick={() => setEnding("ask")}
              disabled={pending !== null || ending === "busy"}
            >
              {ending === "busy" ? "Ending…" : "End"}
            </button>
          )}
          <button type="button" className="chip" onClick={() => setSheetOpen(true)} aria-label="Show transcript">
            <Icon name="list" size={18} />
            <span className="chip__text">Transcript</span>
          </button>
          <Timer endsAt={session.endsAt} finalSeen={session.finalSeen} />
        </div>
      </header>

      <main className="stage__center">
        <Waveform mode={waveMode} interviewer={voice.interviewerSource} you={voice.meter} onZone={setZone} />
        <Captions
          messageId={lastInterviewer?.id ?? null}
          question={lastInterviewer?.text ?? ""}
          final={!!lastInterviewer?.final && !finished}
          finalText={voice.finalText}
          interimText={voice.interimText}
          showLive={voiceActive && ["listening", "thinking", "retry"].includes(voice.phase)}
          thinking={voiceActive ? voice.phase === "thinking" : pending !== null}
          revealing={voiceActive && voice.revealing}
          progress={voice.interviewerProgress}
        />
      </main>

      <footer className="stage__bottom">
        {banner && (
          <p className="banner" role="alert">
            {banner}
          </p>
        )}
        <p className="status" role="status" aria-live="polite">
          <span>{status}</span>
          {voiceActive && voice.phase === "listening" && (
            <span className={`status__zone status__zone--${zone}`}>{ZONE_LABEL[zone]}</span>
          )}
        </p>
        {finished ? (
          <button type="button" className="pill pill--primary pill--large" onClick={() => update((s) => ({ ...s, view: "report" }))}>
            View feedback
          </button>
        ) : (
          <ControlBar
            kind={barKind}
            canDone={voice.canDone}
            doneLabel={voice.phase === "speaking" ? "Skip to my answer" : undefined}
            countdown={voice.countdown}
            onDone={voice.finishNow}
            onType={() => void typeInstead()}
            onRetry={() => void voice.retry()}
            onTap={voice.resumeFromTap}
            voiceCapable={voiceCapable}
            voiceOn={voiceActive}
            onMic={onMic}
            draft={draft}
            onDraft={setDraft}
            onSend={() => void send()}
            sending={pending !== null}
            inputRef={input}
          />
        )}
      </footer>

    </div>

      <TranscriptSheet open={sheetOpen} onClose={() => setSheetOpen(false)} messages={session.messages} pending={pending} />
      <ConfirmDialog
        open={leaving}
        title="Leave the interview?"
        message="You won't get feedback for this interview."
        cancelLabel="Stay"
        confirmLabel="Leave"
        onCancel={() => setLeaving(false)}
        onConfirm={onLeave}
      />
      <ConfirmDialog
        open={ending === "ask"}
        title="End the interview?"
        message="You'll get feedback on the answers you've given so far."
        cancelLabel="Continue"
        confirmLabel="End"
        onCancel={() => setEnding(null)}
        onConfirm={() => void endNow()}
      />
    </div>
  );
}
