"use client";
import { useAppShellMobile } from "@astryxdesign/core/AppShell";
import { Button } from "@astryxdesign/core/Button";
import { Pause, Play, X } from "lucide-react";
import { usePathname, useRouter } from "next/navigation";
import { useCallback, useEffect, useRef, useState } from "react";
import { Scene } from "./scenes";

/** One stop for each job. The tour plays by itself: it opens the real screen, lights it up, and a hand shows where to press.
 *  The hand only points. `press` is for buttons that change nothing but what this visitor sees. */
type Tap = { look: string; press?: boolean };
type Stop = { path: string; title: string; text: string; watch?: string; taps: Tap[] };
const YES: Tap = { look: ".paper footer .big:not(.soft)" };
const STOPS: Stop[] = [
  { path: "/find", title: "1. Find", text: "Press a story. Press a country. Then press Show me.", taps: [{ look: ".paper fieldset:nth-of-type(1) button:nth-of-type(2)", press: true }, { look: ".paper fieldset:nth-of-type(2) button:nth-of-type(2)", press: true }, { look: ".paper footer .big:last-child" }] },
  { path: "/choose", title: "2. Choose", text: "Here is one writer. Do you like them? Press Yes. If not, press Skip.", watch: "Here is one writer. The team says yes or skips.", taps: [{ look: ".paper .writer h2, .paper h2" }, YES] },
  { path: "/letters", title: "3. Send", text: "The letter is already written. Read it. If it is good, press Yes.", watch: "The letter is already written. A manager reads it and says yes.", taps: [{ look: ".letter-body" }, YES] },
  { path: "/replies", title: "4. Read", text: "See what the writer said. Then write back.", watch: "See what the writer said.", taps: [{ look: ".paper .said, .paper blockquote" }, YES] },
];
const PAPER = ".paper", FIRST = 1200, EACH = 2000, REST = 1600, STUCK = 9000;
const KEY = "creatorscout-tour"; // the open stop, or "closed"
const save = (v: string) => { try { localStorage.setItem(KEY, v); } catch { /* private mode: the tour simply plays again next time */ } };
export const playTour = () => dispatchEvent(new Event("play-tour"));

export function useGuide() {
  const [at, setAt] = useState<number | null>(null), router = useRouter(), path = usePathname();
  const go = useCallback((n: number | null) => { setAt(n); save(n === null ? "closed" : String(n)); if (n !== null) router.push(STOPS[n].path); }, [router]);
  useEffect(() => {
    let v: string | null = "closed", t = 0;
    try { v = localStorage.getItem(KEY); } catch { /* storage blocked */ }
    if (v === null) { if (path === "/overview") t = window.setTimeout(() => go(0), 2200); } // a first visit: see Home, then the tour starts
    else if (STOPS[Number(v)]) setAt((n) => n ?? Number(v));
    const play = () => { clearTimeout(t); go(0); }, skip = () => clearTimeout(t); // someone already pressing things doesn't need a tour
    addEventListener("play-tour", play); addEventListener("pointerdown", skip); addEventListener("keydown", skip);
    return () => { clearTimeout(t); removeEventListener("play-tour", play); removeEventListener("pointerdown", skip); removeEventListener("keydown", skip); };
  }, [go, path]);
  return { at, go, setAt };
}

export function Guide({ at, go, setAt, readOnly }: ReturnType<typeof useGuide> & { readOnly: boolean }) {
  const { closeMobileNav } = useAppShellMobile(), path = usePathname(), router = useRouter(), stop = at === null ? null : STOPS[at], here = stop?.path === path, open = at !== null;
  const [playing, setPlaying] = useState(true), box = useRef<HTMLElement>(null), spot = useRef<HTMLDivElement>(null), hand = useRef<HTMLDivElement>(null);
  const finish = useCallback(() => { go(null); router.push("/overview"); }, [go, router]);
  // Each showing starts by itself, unless this person asked their device for less motion.
  useEffect(() => { if (open) setPlaying(!matchMedia("(prefers-reduced-motion: reduce)").matches); }, [open]);
  // Someone who opens another screen from the menu gets that screen's stop.
  useEffect(() => { setAt((n) => { if (n === null || STOPS[n].path === path) return n; const i = STOPS.findIndex((s) => s.path === path); return i < 0 ? n : i; }); }, [path, setAt]);
  useEffect(() => {
    if (!stop) return;
    closeMobileNav();
    let id = 0;
    // Follows the real element, so the light stays on it while the page loads, scrolls or resizes.
    const aim = () => {
      const hit = here ? document.querySelector(PAPER) : null, r = hit?.getBoundingClientRect(), s = spot.current;
      if (s) {
        const top = r ? Math.max(8, r.top - 8) : innerHeight / 2, left = r ? Math.max(8, r.left - 8) : innerWidth / 2;
        s.dataset.on = String(!!r);
        s.style.cssText = `top:${top}px;left:${left}px;width:${r ? Math.min(innerWidth - 8, r.right + 8) - left : 0}px;height:${r ? Math.max(0, Math.min(innerHeight - 8, r.bottom + 8) - top) : 0}px`;
      }
      id = window.setTimeout(aim, 120);
    };
    aim();
    const key = (e: KeyboardEvent) => { if (e.key === "Escape") go(null); };
    const touch = (e: PointerEvent) => { if (!box.current?.contains(e.target as Node)) setPlaying(false); }; // they want to try it: wait for them
    addEventListener("keydown", key); addEventListener("pointerdown", touch);
    return () => { clearTimeout(id); removeEventListener("keydown", key); removeEventListener("pointerdown", touch); };
  }, [stop, here, closeMobileNav, go]);
  // The film: point, press, next, then the next stop.
  useEffect(() => {
    const h = hand.current;
    if (at === null || !stop || !here || !playing || !h) return;
    const still = matchMedia("(prefers-reduced-motion: reduce)").matches, end = FIRST + stop.taps.length * EACH + REST;
    let t = 0, waited = 0, next = 0, last = performance.now(), target: Element | null = null, down = false;
    const timer = setInterval(() => {
      const now = performance.now(), dt = Math.min(250, now - last); last = now;
      if (document.hidden) return;
      if (!document.querySelector(PAPER) && waited < STUCK) { waited += dt; return; } // the page is still loading
      t += dt;
      box.current?.style.setProperty("--done", String(Math.min(1, t / end)));
      if (next < stop.taps.length && t >= FIRST + next * EACH - 700) {
        target = document.querySelector(stop.taps[next].look); down = false;
        target?.scrollIntoView({ block: "center", behavior: still ? "auto" : "smooth" });
        next++;
      }
      h.dataset.on = String(!!target);
      if (target) { const r = target.getBoundingClientRect(); h.style.transform = `translate(${r.left + Math.min(r.width * 0.6, 260)}px, ${r.top + Math.min(r.height * 0.6, 90)}px)`; }
      if (target && !down && t >= FIRST + (next - 1) * EACH + 500) {
        down = true; h.dataset.down = "true"; setTimeout(() => { h.dataset.down = "false"; }, 420);
        if (stop.taps[next - 1].press) (target as HTMLElement).click();
      }
      if (t >= end) { clearInterval(timer); if (at === STOPS.length - 1) finish(); else go(at + 1); }
    }, 60);
    return () => { clearInterval(timer); h.dataset.on = "false"; };
  }, [at, stop, here, playing, go, finish]);
  if (at === null || !stop) return null;
  const last = at === STOPS.length - 1;
  return <div className="guide-layer"><div className="spot" ref={spot} />
    <div className="hand" ref={hand} aria-hidden="true"><svg viewBox="0 0 40 48"><path d="M13 27V7a4 4 0 0 1 8 0v13l11 3a5 5 0 0 1 4 6l-2 10a8 8 0 0 1-8 6h-7a8 8 0 0 1-6-3L4 32a4 4 0 0 1 6-5z" /></svg></div>
    <aside className="guide" ref={box} aria-label="Guide" data-playing={playing}><Scene n={at + 1} /><Button label="Close guide" isIconOnly variant="ghost" size="sm" icon={<X size={16} />} onClick={() => go(null)} />
      <div key={at} className="guide-words" aria-live="polite"><h2>{stop.title}</h2><p>{(readOnly && stop.watch) || stop.text}</p></div>
      <div className="guide-foot"><span role="img" aria-label={`Stop ${at + 1} of ${STOPS.length}`}>{STOPS.map((_, i) => <i key={i} className={i === at ? "now" : i < at ? "past" : ""} />)}</span>
        <Button label={playing ? "Pause" : "Play"} isIconOnly variant="ghost" size="sm" icon={playing ? <Pause size={16} /> : <Play size={16} />} onClick={() => setPlaying(!playing)} />{at > 0 && <Button size="sm" variant="ghost" label="Back" onClick={() => go(at - 1)} />}<Button size="sm" variant="primary" label={last ? "Done" : "Next"} onClick={() => (last ? finish() : go(at + 1))} /></div></aside></div>;
}
