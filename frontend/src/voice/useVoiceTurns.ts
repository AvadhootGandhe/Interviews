// Turn-taking for the voice interview. One small interface for the screen:
//   speaking  -> the interviewer's audio plays, the mic is closed
//   listening -> the mic opens, speech is transcribed live
//   thinking  -> the answer was sent, waiting for the next question
// The mic opens ONLY after the interviewer's audio has ended.
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { ApiError, api } from "../api";
import { startListening, type Listener } from "./listener";
import { acquireMic, setMicOpen, startMeter, unlockAudio, type Meter } from "./mic";
import { isAutoplayBlocked, makeSpeaker } from "./speaker";
import { applyResult, countdownSeconds, emptyTurn, fullText, shouldSend, type TurnState } from "./turn";
import { SILENT_SOURCE, type LevelSource } from "./audio";

export type Phase = "off" | "speaking" | "listening" | "thinking" | "retry" | "tap" | "text" | "ended";

type Options = {
  sessionId: string;
  enabled: boolean;
  last: { id: string; text: string } | null; // the interviewer's newest message
  done: boolean;
  onAnswer: (text: string) => Promise<boolean>; // send an answer; false if it failed
};

const DEFAULT_SILENCE_MS = 2500;

function explain(e: unknown): string {
  if (e instanceof ApiError) return "Voice isn't available right now. You can type your answer.";
  const name = e instanceof DOMException ? e.name : "";
  if (name === "NotAllowedError" || name === "SecurityError") {
    return "Microphone access is blocked. Allow it in your browser, or type your answer.";
  }
  if (name === "NotFoundError") return "No microphone was found. You can type your answer.";
  return "Voice input failed. You can type your answer.";
}

export function useVoiceTurns({ sessionId, enabled, last, done, onAnswer }: Options) {
  const [phase, setPhase] = useState<Phase>(enabled && last ? "speaking" : "off");
  const [turn, setTurnState] = useState<TurnState>(emptyTurn);
  const [meter, setMeter] = useState<Meter | null>(null); // only while the mic is open
  const [now, setNow] = useState(() => Date.now());
  const [notice, setNotice] = useState<string | null>(null);
  const [nonce, setNonce] = useState(0);

  const turnRef = useRef(turn);
  const setTurn = useCallback((t: TurnState) => {
    turnRef.current = t;
    setTurnState(t);
  }, []);

  const latest = useRef({ done, onAnswer });
  latest.current = { done, onAnswer };

  const gen = useRef(0); // bumped to cancel anything still running from an older turn
  const listener = useRef<Listener | null>(null);
  const timers = useRef<{ tick?: number; stopMeter?: () => void }>({});
  const silenceMs = useRef(DEFAULT_SILENCE_MS);
  const submitting = useRef(false);
  const ctl = useRef({} as { begin: (g: number, keepNotice?: boolean) => Promise<void>; submit: (g: number) => Promise<void> });
  const speaker = useMemo(() => makeSpeaker(sessionId), [sessionId]);
  // A stable source for the interviewer's loudness: reads whatever is playing right now.
  const interviewerSource = useMemo<LevelSource>(() => ({ read: () => (speaker.meter ?? SILENT_SOURCE).read() }), [speaker]);
  // How much of Alex's current line has been spoken (0 to 1), for the word-by-word caption.
  const interviewerProgress = useCallback((delayMs?: number) => speaker.progress(delayMs), [speaker]);

  const closeMic = useCallback(async (flush: boolean) => {
    window.clearInterval(timers.current.tick);
    timers.current.tick = undefined;
    timers.current.stopMeter?.();
    timers.current.stopMeter = undefined;
    const l = listener.current;
    listener.current = null;
    if (l) await l.stop({ flush });
    setMicOpen(false);
  }, []);

  const handleDrop = useCallback(
    async (g: number, reason: "unavailable" | "dropped") => {
      if (g !== gen.current) return;
      await closeMic(false);
      const said = fullText(turnRef.current).trim();
      setNotice(
        reason === "unavailable"
          ? "Couldn't reach the voice service. You can type your answer."
          : "The voice connection dropped. What you said so far is kept.",
      );
      setPhase(said ? "retry" : "text");
    },
    [closeMic],
  );

  const begin = useCallback(
    async (g: number, keepNotice = false) => {
      if (!keepNotice) setNotice(null); // keep "couldn't play the voice" visible into the turn
      setTurn(emptyTurn());
      setPhase("listening");
      try {
        const stream = await acquireMic();
        const access = await api.voiceToken(sessionId);
        if (g !== gen.current) return;
        silenceMs.current = access.silence_ms || DEFAULT_SILENCE_MS;
        setMicOpen(true); // the only place the mic opens
        listener.current = startListening(stream, access.url, access.token, {
          onResult: (text, isFinal) => setTurn(applyResult(turnRef.current, text, isFinal, Date.now())),
          onError: (reason) => void handleDrop(g, reason),
        });
        const m = startMeter(stream);
        setMeter(m);
        timers.current.stopMeter = () => {
          m.stop();
          setMeter(null);
        };
        timers.current.tick = window.setInterval(() => {
          const t = Date.now();
          setNow(t);
          if (shouldSend(turnRef.current, t, silenceMs.current)) void ctl.current.submit(g);
        }, 200);
      } catch (e) {
        if (g !== gen.current) return;
        setMicOpen(false);
        setNotice(explain(e));
        setPhase("text");
      }
    },
    [sessionId, setTurn, handleDrop],
  );

  const submit = useCallback(
    async (g: number) => {
      if (submitting.current || !fullText(turnRef.current)) return;
      submitting.current = true;
      setPhase("thinking");
      await closeMic(true); // lets the last words arrive before reading the text
      const text = fullText(turnRef.current).trim();
      if (g !== gen.current) {
        submitting.current = false;
        return;
      }
      const ok = text ? await latest.current.onAnswer(text) : true;
      submitting.current = false;
      if (!ok) setPhase("retry"); // the transcript is kept for "Send again"
    },
    [closeMic],
  );
  ctl.current = { begin, submit };

  // A new interviewer message: speak it, then open the mic.
  useEffect(() => {
    if (!enabled || !last) {
      setPhase("off");
      return;
    }
    const g = ++gen.current;
    const text = last.text;
    void (async () => {
      setPhase("speaking");
      setNotice(null);
      let voiceFailed = false;
      try {
        await speaker.speak(text);
      } catch (e) {
        if (g !== gen.current) return;
        if (isAutoplayBlocked(e)) {
          setPhase("tap");
          return;
        }
        voiceFailed = true;
        setNotice("Couldn't play the voice. Read the caption instead.");
      }
      if (g !== gen.current) return;
      if (latest.current.done) {
        setPhase("ended");
        return;
      }
      await ctl.current.begin(g, voiceFailed);
    })();
    return () => {
      gen.current++;
      speaker.cancel();
      void closeMic(false);
    };
  }, [enabled, last?.id, nonce, speaker, closeMic]); // eslint-disable-line react-hooks/exhaustive-deps

  const switchToText = useCallback(async () => {
    gen.current++;
    speaker.cancel();
    await closeMic(false);
    setTurn(emptyTurn());
    setNotice(null);
    setPhase("text");
  }, [speaker, closeMic, setTurn]);

  const resumeMic = useCallback(() => {
    void ctl.current.begin(++gen.current);
  }, []);

  const retry = useCallback(async () => {
    const text = fullText(turnRef.current).trim();
    if (!text || submitting.current) return;
    submitting.current = true;
    setPhase("thinking");
    const ok = await latest.current.onAnswer(text);
    submitting.current = false;
    if (!ok) setPhase("retry");
  }, []);

  const resumeFromTap = useCallback(() => {
    unlockAudio();
    setNonce((n) => n + 1);
  }, []);

  // Done: while Alex speaks it skips the rest of her audio (your turn starts as if she
  // had finished); while you speak it sends your answer now.
  const phaseRef = useRef(phase);
  phaseRef.current = phase;
  const finishNow = useCallback(() => {
    if (phaseRef.current === "speaking") speaker.cancel();
    else void ctl.current.submit(gen.current);
  }, [speaker]);

  const transcript = fullText(turn);
  const countdown = phase === "listening" ? countdownSeconds(turn, now, silenceMs.current) : null;
  return {
    phase,
    finalText: turn.finalText,
    interimText: turn.interimText,
    transcript,
    meter,
    countdown,
    interviewerSource,
    interviewerProgress,
    revealing: phase === "speaking",
    canDone: phase === "speaking" || (phase === "listening" && transcript !== ""),
    notice,
    finishNow,
    switchToText,
    resumeMic,
    retry,
    resumeFromTap,
  };
}

export type VoiceTurns = ReturnType<typeof useVoiceTurns>;
