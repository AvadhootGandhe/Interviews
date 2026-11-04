// A very faint, fixed star field behind the interview. Drawn once per resize.
import { useEffect, useRef } from "react";

function seeded(seed: number) {
  return () => {
    seed = (seed + 0x6d2b79f5) | 0;
    let t = Math.imul(seed ^ (seed >>> 15), 1 | seed);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

export default function StarField() {
  const ref = useRef<HTMLCanvasElement>(null);
  useEffect(() => {
    const canvas = ref.current;
    const ctx = canvas?.getContext("2d");
    if (!canvas || !ctx) return;
    const draw = () => {
      const r = canvas.getBoundingClientRect();
      const dpr = Math.min(window.devicePixelRatio || 1, 2);
      canvas.width = Math.round(r.width * dpr);
      canvas.height = Math.round(r.height * dpr);
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      ctx.clearRect(0, 0, r.width, r.height);
      const rand = seeded(7);
      const count = Math.min(160, Math.round((r.width * r.height) / 9000));
      ctx.fillStyle = "#ffffff";
      for (let i = 0; i < count; i++) {
        ctx.globalAlpha = 0.06 + rand() * 0.26;
        ctx.beginPath();
        ctx.arc(rand() * r.width, rand() * r.height, 0.35 + rand() * 0.75, 0, Math.PI * 2);
        ctx.fill();
      }
    };
    draw();
    const observer = new ResizeObserver(draw);
    observer.observe(canvas);
    return () => observer.disconnect();
  }, []);
  return <canvas ref={ref} className="starfield" aria-hidden="true" />;
}
