"use client";
import { useEffect, useRef } from "react";
import { cloths } from "@/lib/cloth";

const COLOURS = cloths(12, 5);
const W = 60, PITCH = 84, BASE = 232, GAP = (PITCH - W) / 2;
/** Books of one width on one pitch lean flush against each other at exactly this angle. */
const REST = Math.acos(W / PITCH), HEIGHTS = [214, 178, 196, 168, 204, 186, 222];
const tall = (i: number) => HEIGHTS[i % HEIGHTS.length];

/** A word standing on a shelf, one letter to a book. Press a book and it knocks over the ones after it. */
export function Domino({ word, className }: { word: string; className?: string }) {
  const n = word.length, width = n * PITCH, x = (i: number) => GAP + i * PITCH, svg = useRef<SVGSVGElement>(null);
  /** Standing, the word runs from edge to edge. As the last book falls the view pulls back to keep it in sight. */
  const view = (a: number[], d: number) => { const end = d > 0 ? n - 1 : 0, room = (a[end] / REST) * Math.sin(REST) * tall(end); return `${d > 0 ? 0 : -room} 0 ${width + room} ${BASE + 2}`; };
  const books = useRef<(SVGGElement | null)[]>([]), frame = useRef(0), s = useRef({ a: Array<number>(n).fill(0), dir: 1, down: false });
  useEffect(() => () => cancelAnimationFrame(frame.current), []);

  const press = (from: number, dir: number) => {
    const st = s.current, still = matchMedia("(prefers-reduced-motion: reduce)").matches;
    cancelAnimationFrame(frame.current);
    st.down = !st.down;
    if (st.down && st.a.every((a) => a < 0.01)) st.dir = dir; // books still settling keep their side
    const d = st.dir, row = Array.from({ length: n }, (_, k) => (d > 0 ? k : n - 1 - k)); // in falling order
    const start = row.indexOf(from), v = Array<number>(n).fill(0), live = new Set(st.down ? row.filter((i, k) => k === start || st.a[i] > 0.01) : row);
    const paint = () => { st.a.forEach((a, i) => books.current[i]?.setAttribute("transform", `rotate(${(d * a * 180) / Math.PI} ${d > 0 ? x(i) + W : x(i)} ${BASE})`)); svg.current?.setAttribute("viewBox", view(st.a, d)); };
    if (still) { row.forEach((i, k) => { st.a[i] = st.down && k >= start ? REST : 0; }); paint(); return; }
    let last = performance.now(), age = 0;
    const tick = (now: number) => {
      const dt = Math.min(0.032, (now - last) / 1000); last = now; age += dt;
      let busy = false;
      if (st.down) for (let k = n - 1; k >= 0; k--) { // the book in front first, so none passes through it
        const i = row[k], next = row[k + 1];
        if (!live.has(i)) continue;
        const touch = next === undefined ? 9 : Math.asin((PITCH - W) / Math.min(tall(i), tall(next)));
        v[i] += (7 + 24 * Math.sin(st.a[i])) * dt; st.a[i] += v[i] * dt;
        if (next !== undefined && !live.has(next) && st.a[i] >= touch) { live.add(next); v[next] = 2.4; }
        const limit = next === undefined ? REST : Math.min(REST, st.a[next] + touch);
        if (st.a[i] >= limit) { st.a[i] = limit; v[i] = limit < REST ? v[next] : v[i] > 0.9 ? -0.22 * v[i] : 0; }
        if (st.a[i] < REST || v[i]) busy = true;
      } else row.forEach((i, k) => { // stand up one after another
        if (age < k * 0.045) { busy = true; return; }
        st.a[i] *= Math.exp(-9 * dt); if (st.a[i] < 0.004) st.a[i] = 0; else busy = true;
      });
      paint();
      if (busy) frame.current = requestAnimationFrame(tick);
    };
    frame.current = requestAnimationFrame(tick);
  };

  return <svg ref={svg} className={`domino ${className ?? ""}`} style={{ aspectRatio: `${width} / ${BASE + 2}` }} viewBox={`0 0 ${width} ${BASE + 2}`} preserveAspectRatio="xMidYMax meet" role="button" tabIndex={0} aria-label={`${word}, written on books. Press to knock them over or stand them up`}
    onMouseDown={(e) => e.preventDefault() /* no focus ring for a click */}
    onKeyDown={(e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); press(0, 1); } }}>
    {[...word].map((ch, i) => { const h = tall(i), top = BASE - h; return <g key={i} ref={(el) => { books.current[i] = el; }} className="spine" style={COLOURS[i % 12]} onClick={(e) => { const b = e.currentTarget.getBoundingClientRect(); press(i, e.clientX < b.left + b.width / 2 ? 1 : -1); }}>
      <rect x={x(i)} y={top} width={W} height={h} fill="transparent" />
      <g className="lift"><rect className="binding" x={x(i) + 0.75} y={top} width={W - 1.5} height={h} /><path d={`M${x(i)} ${top + 16}h${W}M${x(i)} ${top + 24}h${W}M${x(i)} ${BASE - 20}h${W}`} /><text x={x(i) + W / 2} y={BASE - 84} textAnchor="middle">{ch}</text></g></g>; })}
    <line x1={-width} x2={2 * width} y1={BASE} y2={BASE} /></svg>;
}
