"use client";
import { useEffect, useRef, useState } from "react";
import { EXAMPLE } from "@/lib/landing";
import { counted } from "@/lib/count";

const ROWS = EXAMPLE.rows, MS = 2600;
/** The example score adds itself up: each bar fills in turn and the big number is always the sum of what the bars show. Plays each time it comes on screen. */
export function Score() {
  const box = useRef<HTMLElement>(null), [t, setT] = useState(1);
  useEffect(() => {
    if (matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    let id = 0;
    const run = () => { const start = performance.now(), step = (now: number) => { const p = Math.min(1, (now - start) / MS); setT(p); if (p < 1) id = requestAnimationFrame(step); }; cancelAnimationFrame(id); id = requestAnimationFrame(step); };
    const io = new IntersectionObserver(([e]) => { if (e.intersectionRatio >= 0.3) { if (!box.current!.dataset.on) { box.current!.dataset.on = "1"; run(); } } else if (!e.isIntersecting) { delete box.current!.dataset.on; cancelAnimationFrame(id); setT(0); } }, { threshold: [0, 0.3] });
    io.observe(box.current!);
    return () => { io.disconnect(); cancelAnimationFrame(id); };
  }, []);
  const now = counted(ROWS.map((r) => r.points), t), one = (n: number, full: number) => n.toFixed(full % 1 ? 1 : 0);
  return <section id="score" className="score" ref={box}><div><h2>A score you can argue with</h2><p>Fixed weights, no model in the loop. The same author always gets the same number, and each part says why.</p><p className="score-name">{EXAMPLE.name}, a fictional author</p><p className="score-total" role="img" aria-label={`${EXAMPLE.total} points`}>{now.reduce((a, b) => a + b, 0).toFixed(1)}</p></div>
    <dl>{ROWS.map((r, i) => <div key={r.label}><dt>{r.label}</dt><dd><div className="meter" role="img" aria-label={`${r.points} of ${r.max} points`} style={{ width: `${r.max * 4}%` }}><i style={{ width: `${(100 * now[i]) / r.max}%` }} /></div><span aria-hidden="true">{one(now[i], r.points)} of {r.max}</span><p>{r.reason}</p></dd></div>)}</dl></section>;
}
