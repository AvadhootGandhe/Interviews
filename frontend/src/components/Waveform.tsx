// The big voice line through the middle of the interview screen.
// Three layered curves, flat at the edges and tallest in the centre. Drawn in
// requestAnimationFrame from refs, so React never re-renders per frame.
import { useEffect, useRef } from "react";
import { prefersReducedMotion } from "../hooks";
import { SILENT_SOURCE, type LevelSource } from "../voice/audio";
import { amplitudeFor, initialLevel, stepLevel, toDb, type Zone } from "../voice/level";
import { CALM, IDLE_AMP, LAYERS, LIVELY, blendFor, breath, curveY, hexToRgb, mixRgb, stepMotion, type Rgb } from "../voice/wave";

export type WaveMode = "interviewer" | "you" | "idle" | "thinking" | "done";

type Props = {
  mode: WaveMode;
  interviewer: LevelSource; // the interviewer's voice while it plays
  you: LevelSource | null; // the candidate's microphone while it is open
  onZone?: (zone: Zone) => void; // level zone changes during the candidate's turn
};

export default function Waveform({ mode, interviewer, you, onZone }: Props) {
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const live = useRef({ mode, interviewer, you, onZone });
  live.current = { mode, interviewer, you, onZone };

  useEffect(() => {
    const canvas = canvasRef.current;
    const ctx = canvas?.getContext("2d");
    if (!canvas || !ctx) return;
    const css = getComputedStyle(canvas);
    const token = (name: string): Rgb => hexToRgb(css.getPropertyValue(name).trim() || "#5fb3ee"); // sky blue, never white
    const palette: Record<"interviewer" | "idle" | Zone, Rgb> = {
      interviewer: token("--wave-interviewer"),
      idle: token("--wave-idle"),
      silent: token("--wave-idle"),
      quiet: token("--level-quiet"),
      good: token("--level-good"),
      loud: token("--level-loud"),
    };
    const still = prefersReducedMotion();

    let width = 1;
    let height = 1;
    let dpr = 1;
    const resize = () => {
      const r = canvas.getBoundingClientRect();
      dpr = Math.min(window.devicePixelRatio || 1, 2);
      width = Math.max(1, Math.round(r.width));
      height = Math.max(1, Math.round(r.height));
      canvas.width = width * dpr;
      canvas.height = height * dpr;
    };
    resize();
    const observer = new ResizeObserver(resize);
    observer.observe(canvas);

    let motion = { amp: 0, phase: 0 };
    let color: Rgb = palette.idle;
    let level = initialLevel(performance.now());
    let zone: Zone = "silent";
    let lastMode: WaveMode = live.current.mode;
    let last = performance.now();
    let raf = 0;

    const frame = (t: number) => {
      const dt = Math.min(64, Math.max(0, t - last)); // no jump after a hidden tab
      last = t;
      const { mode: m, interviewer: interviewerSource, you: youSource, onZone: report } = live.current;

      if (m !== lastMode) {
        if (lastMode === "you") {
          level = initialLevel(t); // the next turn starts fresh
          zone = "silent";
        }
        lastMode = m;
      }

      // Reduced motion: no slow looping "breathing" (a vestibular trigger), just a calm line.
      let target = still ? IDLE_AMP * 0.8 : breath(t);
      let targetColor = palette.idle;
      if (m === "you") {
        const reading = (youSource ?? SILENT_SOURCE).read();
        level = stepLevel(level, reading, t);
        if (level.zone.shown !== zone) {
          zone = level.zone.shown;
          report?.(zone);
        }
        target = Math.max(target, amplitudeFor(toDb(reading.rms)) * 0.95);
        targetColor = palette[zone];
      } else if (m === "interviewer") {
        // speech audio is mastered quieter than a raised voice: lift it so his line reads clearly
        target = Math.max(target, amplitudeFor(toDb(interviewerSource.read().rms) + 6) * 0.9);
        targetColor = palette.interviewer;
      } else if (m === "done") {
        target = 0;
      }

      motion = stepMotion(motion, target, dt, still, m === "interviewer" ? CALM : LIVELY);
      color = mixRgb(color, targetColor, blendFor(dt));

      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      ctx.clearRect(0, 0, width, height);
      const mid = height / 2;
      const reach = height * 0.44;
      const rgb = color.map(Math.round).join(",");
      ctx.lineCap = "round";
      ctx.lineJoin = "round";
      for (const layer of LAYERS) {
        ctx.strokeStyle = `rgba(${rgb},${layer.opacity})`;
        ctx.lineWidth = layer.width;
        ctx.beginPath();
        for (let px = 0; px <= width; px += 2) {
          const y = mid - curveY((px / width) * 2 - 1, motion.amp, motion.phase, layer) * reach;
          if (px === 0) ctx.moveTo(px, y);
          else ctx.lineTo(px, y);
        }
        ctx.stroke();
      }
      raf = requestAnimationFrame(frame);
    };
    raf = requestAnimationFrame(frame);

    return () => {
      cancelAnimationFrame(raf);
      observer.disconnect();
    };
  }, []);

  return <canvas ref={canvasRef} className="waveform" aria-hidden="true" />;
}
