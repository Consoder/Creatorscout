"use client";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useId, useLayoutEffect, useMemo, useRef, useState } from "react";
import { type Book, DEPTH, fit, LIFT, place, rise } from "@/lib/shelf";

const useLayout = typeof window === "undefined" ? useEffect : useLayoutEffect;

/** A shelf of line-drawn books that rise around the pointer. Each book stands for one record; arrow keys walk the shelf. */
export function Shelf({ books, height: fixed = 230, fill, label, idle }: { books: Book[]; height?: number; fill?: boolean; label: string; idle: React.ReactNode }) {
  const box = useRef<HTMLDivElement>(null), nodes = useRef<(SVGGElement | null)[]>([]), hatch = useId();
  const caption = useRef<HTMLParagraphElement>(null), [room, setRoom] = useState(0), height = fill ? Math.min(400, Math.max(150, room)) : fixed;
  const [width, setWidth] = useState(0), [active, setActive] = useState(-1), [tab, setTab] = useState(0), router = useRouter();
  const placed = useMemo(() => place(books, width, height), [books, width, height]);
  const sim = useRef({ y: [] as number[], v: [] as number[], px: null as number | null, raf: 0, last: 0, calm: false });

  useLayout(() => {
    const el = box.current!, read = () => { setWidth(el.clientWidth); setRoom(el.clientHeight - caption.current!.offsetHeight - 8); }, ro = new ResizeObserver(read);
    read(); ro.observe(el);
    sim.current.calm = matchMedia("(prefers-reduced-motion: reduce)").matches;
    return () => ro.disconnect();
  }, []);

  const wake = useCallback(() => {
    const s = sim.current;
    if (s.raf) return;
    s.last = performance.now();
    const tick = (t: number) => {
      const steps = Math.min(4, Math.max(1, Math.round((t - s.last) / 8))); s.last = t;
      let moving = false;
      placed.forEach((b, i) => {
        const goal = s.px == null ? 0 : rise(b.x + b.w / 2 - s.px);
        let y = s.y[i] ?? 0, v = s.v[i] ?? 0;
        if (s.calm) { y = goal; v = 0; }
        else for (let k = 0; k < steps; k++) { v += (goal - y) * 0.032 - v * 0.19; y += v; }
        if (Math.abs(goal - y) + Math.abs(v) > 0.05) moving = true; else { y = goal; v = 0; }
        s.y[i] = y; s.v[i] = v;
        nodes.current[i]?.setAttribute("transform", `translate(0 ${-y.toFixed(2)})`);
      });
      s.raf = moving ? requestAnimationFrame(tick) : 0;
    };
    s.raf = requestAnimationFrame(tick);
  }, [placed]);

  const point = useCallback((x: number | null) => {
    sim.current.px = x;
    setActive(x == null ? -1 : placed.findIndex((b) => x >= b.x - 1 && x <= b.x + b.w + 1));
    wake();
  }, [placed, wake]);

  // One wave along the shelf when it first fills, so it is clear that it moves.
  const greeted = useRef(false);
  useEffect(() => {
    const s = sim.current;
    if (!placed.length) return;
    if (greeted.current || s.calm) { wake(); return; }
    greeted.current = true;
    const end = placed[placed.length - 1].x + 120, start = performance.now();
    let id = 0;
    const sweep = (t: number) => { const p = (t - start) / 1300; if (p >= 1) { s.px = null; wake(); return; } s.px = -60 + (end + 60) * p; wake(); id = requestAnimationFrame(sweep); };
    id = requestAnimationFrame(sweep);
    return () => { cancelAnimationFrame(id); s.px = null; };
  }, [placed, wake]);
  useEffect(() => () => { cancelAnimationFrame(sim.current.raf); sim.current.raf = 0; }, [placed]);

  const focus = (i: number) => { const n = Math.min(placed.length - 1, Math.max(0, i)); setTab(n); nodes.current[n]?.closest<SVGAElement>("a")?.focus(); };
  const shown = placed[active];
  return <div className={fill ? "shelf fill" : "shelf"} ref={box}>
    <p className="shelf-caption" ref={caption}>{shown ? <><strong>{shown.title}</strong><span>{shown.fictional && "Fictional. "}{shown.caption}</span></> : idle}</p>
    <svg width={width || "100%"} height={height} role="group" aria-label={label} onPointerMove={(e) => point(e.clientX - e.currentTarget.getBoundingClientRect().left)} onPointerLeave={() => point(null)}>
      <defs><pattern id={hatch} width="5" height="5" patternUnits="userSpaceOnUse" patternTransform="rotate(45)"><rect width="5" height="5" className="plate" /><line x1="0" y1="0" x2="0" y2="5" className="hatching" /></pattern></defs>
      {placed.map((b, i) => {
        const top = height - 1 - b.h, { x: dx, y: dy } = DEPTH, r = b.x + b.w;
        const art = <g ref={(n) => { nodes.current[i] = n; }} className={`book${b.cloth ? " bound" : ""}${i === active ? " lit" : ""}`} style={b.cloth}>
          <path className="plate" d={`M${r} ${top}l${dx} ${-dy}V${height + LIFT}H${r}Z`} /><path className="plate" d={`M${b.x} ${top}l${dx} ${-dy}h${b.w}l${-dx} ${dy}Z`} />
          <path className="pages" d={`M${b.x + b.w * 0.33} ${top}l${dx} ${-dy}M${b.x + b.w * 0.66} ${top}l${dx} ${-dy}`} />
          <rect x={b.x} y={top} width={b.w} height={b.h + LIFT} fill={b.fictional ? `url(#${hatch})` : undefined} className={b.fictional ? "spine" : "plate spine"} />
          <path className="pages" d={`M${b.x} ${top + 7}h${b.w}`} />
          <text transform={`translate(${b.x + b.w / 2} ${top + 15}) rotate(90)`} dominantBaseline="central">{fit(b.title, b.h)}</text></g>;
        const name = `${b.title}. ${b.fictional ? "Fictional. " : ""}${b.caption}`;
        return b.href ? <a key={b.key} href={b.href} aria-label={name} tabIndex={i === Math.min(tab, placed.length - 1) ? 0 : -1} onFocus={() => point(b.x + b.w / 2)} onBlur={() => point(null)}
          onClick={(e) => { if (!e.metaKey && !e.ctrlKey && !e.shiftKey) { e.preventDefault(); router.push(b.href!); } }}
          onKeyDown={(e) => { if (e.key === "ArrowRight" || e.key === "ArrowLeft") { e.preventDefault(); focus(i + (e.key === "ArrowRight" ? 1 : -1)); } }}>{art}</a> : <g key={b.key} role="img" aria-label={name}>{art}</g>;
      })}
      <line className="board" x1="0" x2={width} y1={height - 0.5} y2={height - 0.5} />
    </svg></div>;
}
