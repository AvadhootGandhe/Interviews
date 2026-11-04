// The full conversation in a glass sheet: right side on desktop, bottom sheet on phones.
// Fluid: drag it 1:1 from the handle or header, fling to dismiss (momentum projection),
// it springs back if not thrown far enough, resists past open (rubber-band), and every
// motion is a spring from the current position, so it can be grabbed and reversed any time.
// A real dialog: focus moves in, Tab stays inside, Esc closes, focus returns.
import { useEffect, useLayoutEffect, useRef, type KeyboardEvent, type PointerEvent } from "react";
import { prefersReducedMotion } from "../hooks";
import {
  SPRING_DEFAULT, SPRING_DRAWER, atRest, project, rubberband, stepSpring, velocityFrom, type Sample, type SpringParams,
} from "../motion/spring";
import type { Message } from "../session";
import ChatBubble from "./ChatBubble";
import Icon from "./Icon";

type Props = { open: boolean; onClose: () => void; messages: Message[]; pending: string | null };

const PHONE = "(max-width: 600px)";
const DRAG_SLOP = 6; // px before a press becomes a drag, so taps stay taps

export default function TranscriptSheet({ open, onClose, messages, pending }: Props) {
  const sheet = useRef<HTMLDivElement>(null);
  const backdrop = useRef<HTMLDivElement>(null);
  const closeBtn = useRef<HTMLButtonElement>(null);
  const end = useRef<HTMLDivElement>(null);
  const returnTo = useRef<HTMLElement | null>(null);
  const reduced = useRef(false);
  // x: offset from fully open (0) to fully closed (size), along the sheet's axis
  const m = useRef({ x: 0, v: 0, target: 0, params: SPRING_DEFAULT as SpringParams, size: 1, axis: "x" as "x" | "y", raf: 0, dragging: false });
  const drag = useRef<{ id: number; start: number; from: number; engaged: boolean; samples: Sample[] } | null>(null);

  const apply = () => {
    const s = m.current;
    const el = sheet.current;
    if (!el) return;
    const progress = Math.min(1, Math.max(0, 1 - s.x / s.size)); // 1 = open
    if (reduced.current) {
      el.style.transform = "none";
      el.style.opacity = String(progress); // reduced motion: a cross-fade, no sliding
    } else {
      el.style.transform = s.axis === "y" ? `translate3d(0, ${s.x}px, 0)` : `translate3d(${s.x}px, 0, 0)`;
    }
    if (backdrop.current) backdrop.current.style.opacity = String(progress);
    document.documentElement.style.setProperty("--sheet-progress", progress.toFixed(4)); // pushes the page back on phones
  };

  const run = () => {
    const s = m.current;
    if (s.raf) return;
    let last = performance.now();
    const frame = (t: number) => {
      const dt = Math.min(32, t - last);
      last = t;
      if (!s.dragging) {
        const next = stepSpring({ x: s.x, v: s.v }, s.target, s.params, dt);
        s.x = next.x;
        s.v = next.v;
        if (atRest(next, s.target)) {
          s.x = s.target;
          s.v = 0;
          apply();
          s.raf = 0;
          return;
        }
      }
      apply();
      s.raf = requestAnimationFrame(frame);
    };
    s.raf = requestAnimationFrame(frame);
  };

  const animateTo = (target: number, params: SpringParams) => {
    const s = m.current;
    s.target = target;
    s.params = params;
    if (reduced.current) {
      s.x = target;
      s.v = 0;
      apply();
    } else run();
  };

  const measure = () => {
    const s = m.current;
    const el = sheet.current;
    if (!el) return;
    const phone = window.matchMedia(PHONE).matches;
    s.axis = phone ? "y" : "x";
    const r = el.getBoundingClientRect();
    s.size = Math.max(1, phone ? r.height + 8 : r.width + 24);
  };

  // Start closed, before the first paint.
  useLayoutEffect(() => {
    reduced.current = prefersReducedMotion();
    measure();
    m.current.x = m.current.target = m.current.size;
    apply();
    const onResize = () => {
      const wasOpen = m.current.target === 0;
      measure();
      m.current.x = m.current.target = wasOpen ? 0 : m.current.size;
      apply();
    };
    window.addEventListener("resize", onResize);
    const s = m.current;
    return () => {
      window.removeEventListener("resize", onResize);
      cancelAnimationFrame(s.raf);
      s.raf = 0; // otherwise a later run() thinks a loop is still going and never animates
      document.documentElement.style.removeProperty("--sheet-progress");
    };
  }, []); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    animateTo(open ? 0 : m.current.size, SPRING_DEFAULT); // from wherever it is now
    if (open) {
      returnTo.current = document.activeElement as HTMLElement | null;
      closeBtn.current?.focus({ preventScroll: true });
      end.current?.scrollIntoView({ block: "end" });
    } else {
      returnTo.current?.focus?.({ preventScroll: true });
    }
  }, [open]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    if (open) end.current?.scrollIntoView({ block: "end" });
  }, [open, messages.length, pending]);

  // ---- drag to dismiss ----
  const pos = (e: PointerEvent) => (m.current.axis === "y" ? e.clientY : e.clientX);

  const onPointerDown = (e: PointerEvent<HTMLDivElement>) => {
    if ((e.target as HTMLElement).closest("button") || !open) return;
    e.currentTarget.setPointerCapture(e.pointerId);
    drag.current = { id: e.pointerId, start: pos(e), from: m.current.x, engaged: false, samples: [{ t: e.timeStamp, p: pos(e) }] };
  };

  const onPointerMove = (e: PointerEvent<HTMLDivElement>) => {
    const d = drag.current;
    const s = m.current;
    if (!d || e.pointerId !== d.id) return;
    const p = pos(e);
    if (!d.engaged) {
      if (Math.abs(p - d.start) < DRAG_SLOP) return;
      d.engaged = true; // grab it where it is, even mid-animation
      d.start = p;
      d.from = s.x;
      s.dragging = true;
      s.v = 0;
      run();
    }
    d.samples.push({ t: e.timeStamp, p });
    if (d.samples.length > 12) d.samples.shift();
    const raw = d.from + (p - d.start); // 1:1 with the pointer, keeping the grab offset
    s.x = raw < 0 ? rubberband(raw, s.size) : raw;
    if (reduced.current) apply();
  };

  const onPointerUp = (e: PointerEvent<HTMLDivElement>) => {
    const d = drag.current;
    drag.current = null;
    const s = m.current;
    if (!d || e.pointerId !== d.id || !d.engaged) return;
    s.dragging = false;
    const v = velocityFrom(d.samples);
    s.v = v; // hand the finger's speed to the spring: no seam
    if (s.x + project(v) > s.size * 0.5) onClose(); // where the flick is going, not where it let go
    else animateTo(0, SPRING_DRAWER);
  };

  // ---- keyboard ----
  const onKeyDown = (e: KeyboardEvent<HTMLDivElement>) => {
    if (e.key === "Escape") {
      e.stopPropagation();
      onClose();
      return;
    }
    if (e.key !== "Tab" || !sheet.current) return;
    const focusable = sheet.current.querySelectorAll<HTMLElement>("button, [href], [tabindex]:not([tabindex='-1'])");
    const first = focusable[0];
    const last = focusable[focusable.length - 1];
    if (e.shiftKey && document.activeElement === first) {
      e.preventDefault();
      last?.focus();
    } else if (!e.shiftKey && document.activeElement === last) {
      e.preventDefault();
      first?.focus();
    }
  };

  return (
    <div className={`sheet-layer${open ? " is-open" : ""}`} inert={!open} aria-hidden={!open}>
      <div ref={backdrop} className="sheet-backdrop" onClick={onClose} />
      <div ref={sheet} className="sheet" role="dialog" aria-modal="true" aria-labelledby="sheet-title" onKeyDown={onKeyDown}>
        <div
          className="sheet__drag"
          onPointerDown={onPointerDown}
          onPointerMove={onPointerMove}
          onPointerUp={onPointerUp}
          onPointerCancel={onPointerUp}
        >
          <div className="sheet__grabber" aria-hidden="true" />
          <header className="sheet__head">
            <h2 id="sheet-title" className="sheet__title">
              Transcript
            </h2>
            <button ref={closeBtn} type="button" className="round round--small" onClick={onClose} aria-label="Close transcript">
              <Icon name="xmark" size={16} />
            </button>
          </header>
        </div>
        <div className="sheet__body" tabIndex={0} aria-label="Conversation">
          {messages.map((msg) => (
            <ChatBubble key={msg.id} message={msg} />
          ))}
          {pending !== null && <ChatBubble message={{ id: "pending", role: "candidate", text: pending }} />}
          <div ref={end} />
        </div>
      </div>
    </div>
  );
}
