// The daylight voice ribbon: the interview's three curves, in soft sky, lavender and peach,
// breathing slowly behind a hero. Decorative only. Drawn from refs in requestAnimationFrame.
import { useEffect, useRef } from "react";
import { prefersReducedMotion } from "../hooks";
import { LAYERS, curveY, hexToRgb } from "../voice/wave";

const TOKENS = ["--ribbon-1", "--ribbon-2", "--ribbon-3"]; // back to front, like LAYERS
const AMP = 0.62; // calm, but clearly a voice line
const CYCLE_MS = 9000; // one slow breath: calm, never busy at the edge of vision
const DRIFT_MS = 7000; // how slowly the curves travel

export default function Ribbon({ className = "" }: { className?: string }) {
  const canvasRef = useRef<HTMLCanvasElement>(null);

  useEffect(() => {
    const canvas = canvasRef.current;
    const ctx = canvas?.getContext("2d");
    if (!canvas || !ctx) return;
    const css = getComputedStyle(canvas);
    let colors: string[] = [];
    const readColors = () => {
      colors = TOKENS.map((t) => hexToRgb(css.getPropertyValue(t).trim() || "#8ecdf7").join(","));
    };
    readColors();
    const scheme = window.matchMedia("(prefers-color-scheme: dark)");
    const onScheme = () => {
      readColors(); // light <-> dark switched while the page is open
      if (still) draw(0);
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
      if (still) draw(0);
    };

    const draw = (t: number) => {
      const amp = still ? AMP : AMP * (0.9 + 0.1 * Math.sin((t / CYCLE_MS) * 2 * Math.PI));
      const phase = still ? 0.6 : t / DRIFT_MS;
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      ctx.clearRect(0, 0, width, height);
      ctx.lineCap = "round";
      ctx.lineJoin = "round";
      const mid = height / 2;
      const reach = height * 0.42;
      LAYERS.forEach((layer, i) => {
        ctx.strokeStyle = `rgba(${colors[i]},${0.35 + 0.55 * layer.opacity})`;
        ctx.lineWidth = layer.width + 1;
        ctx.beginPath();
        for (let px = 0; px <= width; px += 2) {
          const y = mid - curveY((px / width) * 2 - 1, amp, phase, layer) * reach;
          if (px === 0) ctx.moveTo(px, y);
          else ctx.lineTo(px, y);
        }
        ctx.stroke();
      });
    };

    let raf = 0;
    const frame = (t: number) => {
      draw(t);
      raf = requestAnimationFrame(frame);
    };
    const play = () => {
      if (still || raf || document.hidden) return;
      raf = requestAnimationFrame(frame);
    };
    const pause = () => {
      cancelAnimationFrame(raf);
      raf = 0;
    };
    const onVisibility = () => (document.hidden ? pause() : play());

    resize();
    const observer = new ResizeObserver(resize);
    observer.observe(canvas);
    document.addEventListener("visibilitychange", onVisibility);
    scheme.addEventListener("change", onScheme);
    play();

    return () => {
      pause(); // resets the id to 0, so StrictMode's second run animates again
      observer.disconnect();
      document.removeEventListener("visibilitychange", onVisibility);
      scheme.removeEventListener("change", onScheme);
    };
  }, []);

  return <canvas ref={canvasRef} className={`ribbon ${className}`.trim()} aria-hidden="true" />;
}
