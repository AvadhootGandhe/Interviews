// The current question in large type, and the candidate's words as they speak.
// While Alex speaks, the question appears word by word with her voice, a moment after each
// word is heard (see voice/reveal.ts). The caption never scrolls: it shows at most three
// lines, and a longer question continues on a fresh "page" from the top line, like
// subtitles (see voice/pages.ts). Screen readers get the whole question at once.
//
// Turn changes flow instead of snapping: the previous question and the candidate's answer
// stay on screen (in their "thinking" look) until Alex's first new word is due, then drift
// up and fade out; the new question shows only once they are gone, so text never overlaps.
import { useEffect, useLayoutEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { pageOf, pagesFromLines, linesOf } from "../voice/pages";
import { shownCount, timeline, words } from "../voice/reveal";

const DELAY_MS = 300; // each word shows just after it is heard, which reads naturally
const MAX_LINES = 3; // never more lines than this on screen
const LIVE_RESERVE_PX = 80; // room kept for the candidate's live words under the question
const AUTO_PAGE_MS = 3500; // text mode: how long each page of a long question stays
const HOLD_MAX_MS = 3000; // the old turn waits this long at most for Alex's first word
const EXIT_MS = 260; // matches the caption-out animation

type Props = {
  messageId: string | null;
  question: string;
  final: boolean;
  finalText: string;
  interimText: string;
  showLive: boolean;
  thinking: boolean; // the answer was sent and Alex is preparing her reply
  revealing: boolean; // Alex's audio for this question is loading or playing
  progress: (delayMs?: number) => number | null; // how much has been heard, 0 to 1, minus a delay
};

type Outgoing = { id: string; text: string; final: boolean; said: string };
type Range = [number, number];

export default function Captions({
  messageId, question, final, finalText, interimText, showLive, thinking, revealing, progress,
}: Props) {
  const list = useMemo(() => words(question), [question]);
  const starts = useMemo(() => timeline(list), [list]);

  // Count of words shown, tied to the message it belongs to (no flash of a new question).
  const [shown, setShown] = useState<{ id: string | null; n: number }>({ id: null, n: 0 });
  const frame = useRef(0);

  useEffect(() => {
    if (!revealing) return;
    let last = -1;
    const tick = () => {
      const f = progress(DELAY_MS); // measured in real seconds, after the speakers' own delay
      const n = f === null ? last : shownCount(starts, f);
      if (n !== last && n >= 0) {
        last = n;
        setShown({ id: messageId, n });
      }
      frame.current = requestAnimationFrame(tick);
    };
    frame.current = requestAnimationFrame(tick);
    return () => {
      cancelAnimationFrame(frame.current);
      frame.current = 0; // StrictMode runs effects twice: a stale id would stop the loop
    };
  }, [revealing, messageId, starts, progress]);

  // When the clip ends, its last words still wait the same delay before they show.
  const [tail, setTail] = useState(false);
  const wasRevealing = useRef(revealing);
  useEffect(() => {
    const ended = wasRevealing.current && !revealing;
    wasRevealing.current = revealing;
    if (!ended) return;
    setTail(true);
    const t = window.setTimeout(() => setTail(false), DELAY_MS);
    return () => window.clearTimeout(t);
  }, [revealing]);

  const visible = !revealing && !tail ? list.length : shown.id === messageId ? shown.n : 0;

  // Was this question spoken by voice? Then its last page stays when Alex finishes.
  const revealedId = useRef<string | null>(null);
  if (revealing && messageId) revealedId.current = messageId;
  const spoken = messageId !== null && revealedId.current === messageId;

  // -- pages: measure the full question once, split it into chunks of lines -------
  const box = useRef<HTMLDivElement | null>(null);
  const measure = useRef<HTMLParagraphElement | null>(null);
  const [pages, setPages] = useState<{ q: string; ranges: Range[] }>({ q: "", ranges: [] });

  useLayoutEffect(() => {
    const el = measure.current;
    const area = box.current;
    if (!el || !area) return;
    const run = () => {
      const spans = [...el.querySelectorAll<HTMLElement>("[data-w]")];
      if (!spans.length) return setPages({ q: question, ranges: [] });
      const lineH = parseFloat(getComputedStyle(el).lineHeight) || 36;
      const fit = Math.floor((area.clientHeight - LIVE_RESERVE_PX) / lineH);
      const perPage = Math.max(1, Math.min(MAX_LINES, fit));
      const ranges = pagesFromLines(linesOf(spans.map((s) => s.offsetTop)), perPage);
      setPages((p) => (p.q === question && same(p.ranges, ranges) ? p : { q: question, ranges }));
    };
    run();
    const ro = new ResizeObserver(run);
    ro.observe(area);
    return () => ro.disconnect();
  }, [question]);

  const ranges: Range[] = pages.q === question && pages.ranges.length ? pages.ranges : [[0, list.length]];
  const paged = ranges.length > 1;

  // Text mode (never spoken): a long question turns its pages by itself, once.
  const [autoPage, setAutoPage] = useState<{ id: string | null; n: number }>({ id: null, n: 0 });
  useEffect(() => {
    if (revealing || spoken || !paged) return;
    const n = autoPage.id === messageId ? autoPage.n : 0;
    if (n >= ranges.length - 1) return;
    const t = window.setTimeout(() => setAutoPage({ id: messageId, n: n + 1 }), AUTO_PAGE_MS);
    return () => window.clearTimeout(t);
  }, [revealing, spoken, paged, ranges.length, autoPage, messageId]);

  const page = revealing || tail
    ? pageOf(ranges, Math.max(0, visible - 1))
    : spoken
      ? ranges.length - 1
      : autoPage.id === messageId ? Math.min(autoPage.n, ranges.length - 1) : 0;
  const [from, to] = ranges[Math.min(page, ranges.length - 1)];
  const pageText = list.slice(from, to).join(" ");

  // -- the outgoing turn -------------------------------------------------
  const live = `${finalText} ${interimText}`.trim();
  const said = useRef(""); // the candidate's last words for this question
  useEffect(() => {
    if (showLive && live) said.current = live;
  }, [showLive, live]);

  const prev = useRef({ id: messageId, text: pageText, final });
  const [out, setOut] = useState<Outgoing | null>(null);
  const [leaving, setLeaving] = useState(false);

  // Before paint, so the old turn never disappears for even one frame.
  useLayoutEffect(() => {
    const p = prev.current;
    if (p.id !== null && p.id !== messageId && p.text) {
      setOut({ id: p.id, text: p.text, final: p.final, said: said.current });
      setLeaving(false);
    }
    said.current = "";
  }, [messageId]);

  // Remember what is on screen now (after the swap above has read the old one).
  useEffect(() => {
    prev.current = { id: messageId, text: pageText, final };
  });

  // Leave when Alex's first word shows (at once if nothing is revealed), or after a cap.
  useEffect(() => {
    if (!out || leaving) return;
    if (visible > 0) {
      setLeaving(true);
      return;
    }
    const t = window.setTimeout(() => setLeaving(true), HOLD_MAX_MS);
    return () => window.clearTimeout(t);
  }, [out, leaving, visible]);

  useEffect(() => {
    if (!leaving) return;
    const t = window.setTimeout(() => {
      setOut(null);
      setLeaving(false);
    }, EXIT_MS);
    return () => window.clearTimeout(t);
  }, [leaving]);

  const textClass = `caption-q__text${paged ? " caption-q__text--paged" : ""}`;

  return (
    <div className="captions" ref={box}>
      <div className="captions__stack">
        {out && (
          <div
            key={`out-${out.id}`}
            className={`caption-layer caption-layer--out is-thinking${leaving ? " is-leaving" : ""}`}
            aria-hidden="true"
          >
            {out.final && <span className="caption-q__tag">Last question</span>}
            <p className="caption-q__text caption-q__text--paged">{out.text}</p>
            {out.said && <LiveTail text={out.said} />}
          </div>
        )}
        <div
          key={messageId ?? "none"}
          className={`caption-layer caption-q${thinking ? " is-thinking" : ""}${out ? " is-waiting" : ""}`}
          aria-live="polite"
        >
          {final && <span className="caption-q__tag">Last question</span>}
          {/* Hidden full copy: measures where each word wraps, so pages match the screen. */}
          <p ref={measure} className={`${textClass} caption-measure`} aria-hidden="true">
            {list.map((w, i) => (
              <span key={i}>
                {i > 0 && " "}
                <span data-w="">{w}</span>
              </span>
            ))}
          </p>
          <p
            key={`page-${page}`}
            className={`${textClass}${page > 0 ? " caption-page--next" : ""}`}
            aria-hidden="true"
          >
            {list.slice(from, to).map((w, k) => {
              const i = from + k;
              return (
                <span key={i}>
                  {k > 0 && " "}
                  <span className={i < visible ? "caption-word caption-word--on" : "caption-word"}>{w}</span>
                </span>
              );
            })}
          </p>
          <p className="sr-only">{question}</p>
          {showLive && live && (
            <LiveTail text={live} label="What you said">
              <span>{finalText}</span> <span className="caption-live__dim">{interimText}</span>
            </LiveTail>
          )}
        </div>
      </div>
    </div>
  );
}

/** The candidate's words: only the newest two lines show, older ones fade off the top. */
function LiveTail({ text, label, children }: { text: string; label?: string; children?: ReactNode }) {
  const el = useRef<HTMLParagraphElement | null>(null);
  const [cut, setCut] = useState(false); // older lines are hidden: fade the top edge
  useLayoutEffect(() => {
    const p = el.current;
    if (p) setCut(p.scrollHeight > p.clientHeight + 1);
  }, [text]);
  return (
    <p ref={el} className={`caption-live${cut ? " caption-live--cut" : ""}`} aria-label={label}>
      <span className="caption-live__inner">{children ?? text}</span>
    </p>
  );
}

function same(a: Range[], b: Range[]): boolean {
  return a.length === b.length && a.every(([s, e], i) => s === b[i][0] && e === b[i][1]);
}
