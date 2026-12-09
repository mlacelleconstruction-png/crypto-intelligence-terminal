"use client";
import { useEffect, useRef } from "react";

/** Purely decorative ambient animation. It displays no data and implies no activity. */
export default function NeuralBackground() {
  const ref = useRef<HTMLCanvasElement>(null);
  useEffect(() => {
    const c = ref.current!;
    const ctx = c.getContext("2d")!;
    let raf = 0;
    const N = 46;
    const pts = Array.from({ length: N }, () => ({ x: Math.random(), y: Math.random(), vx: (Math.random() - 0.5) * 0.00025, vy: (Math.random() - 0.5) * 0.00025 }));
    const resize = () => { c.width = window.innerWidth; c.height = window.innerHeight; };
    resize();
    window.addEventListener("resize", resize);
    const draw = () => {
      ctx.clearRect(0, 0, c.width, c.height);
      for (const p of pts) {
        p.x += p.vx; p.y += p.vy;
        if (p.x < 0 || p.x > 1) p.vx *= -1;
        if (p.y < 0 || p.y > 1) p.vy *= -1;
      }
      for (let i = 0; i < N; i++) for (let j = i + 1; j < N; j++) {
        const dx = (pts[i].x - pts[j].x) * c.width, dy = (pts[i].y - pts[j].y) * c.height;
        const d = Math.hypot(dx, dy);
        if (d < 180) {
          ctx.strokeStyle = `rgba(168,85,247,${0.08 * (1 - d / 180)})`;
          ctx.beginPath(); ctx.moveTo(pts[i].x * c.width, pts[i].y * c.height); ctx.lineTo(pts[j].x * c.width, pts[j].y * c.height); ctx.stroke();
        }
      }
      for (const p of pts) { ctx.fillStyle = "rgba(224,64,251,0.25)"; ctx.beginPath(); ctx.arc(p.x * c.width, p.y * c.height, 1.4, 0, 7); ctx.fill(); }
      raf = requestAnimationFrame(draw);
    };
    draw();
    return () => { cancelAnimationFrame(raf); window.removeEventListener("resize", resize); };
  }, []);
  return <canvas ref={ref} className="pointer-events-none fixed inset-0 -z-10 opacity-70" aria-hidden />;
}
