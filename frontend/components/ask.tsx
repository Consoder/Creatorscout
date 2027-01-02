"use client";
import { ArrowLeft, ArrowRight, ArrowUp, X } from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import { api } from "@/lib/api";

type Leaf = { q?: string; a?: string; more?: string[]; go?: { label: string; href: string } };
type Mood = "idle" | "think" | "happy" | "puzzled";
const HELLO: Leaf = { a: "Hi! What do you want to know?", more: ["What is this?", "How do I start?", "What are the roles?", "Who made this?"] };
/** Inside, the helper also counts what is on the screen. The server decides what it may say. */
const INSIDE: Leaf = { a: "Hi! I can count and find things for you.", more: ["What is this page?", "What is waiting for me?", "How many writers are approved?", "How many letters are waiting?"] };
const PAGES = ["overview", "find", "choose", "letters", "replies", "creators", "campaigns", "research", "outreach", "conversations", "pipeline", "community", "tasks", "analytics"];
const wait = (ms: number) => new Promise((r) => setTimeout(r, ms));

/** The helper is a small book. Its eyes follow the pointer, or whatever is being typed. */
function Booky({ mood = "idle", look }: { mood?: Mood; look?: number }) {
  const eyes = useRef<SVGGElement>(null), svg = useRef<SVGSVGElement>(null);
  useEffect(() => {
    const turn = (x: number, y: number) => eyes.current?.style.setProperty("transform", `translate(${x}px, ${y}px)`);
    if (mood === "think") return turn(3, -5);
    if (look !== undefined) return turn(Math.min(5, look / 5 - 5), 5);
    const follow = (e: PointerEvent) => { const r = svg.current!.getBoundingClientRect(), x = e.clientX - r.left - r.width / 2, y = e.clientY - r.top - r.height / 2, d = Math.hypot(x, y) || 1, k = Math.min(5, d / 30); turn((x / d) * k, (y / d) * k); };
    turn(0, 0);
    window.addEventListener("pointermove", follow, { passive: true });
    return () => window.removeEventListener("pointermove", follow);
  }, [mood, look]);
  return <svg ref={svg} className="booky" data-mood={mood} viewBox="0 0 120 130" aria-hidden="true">
    <path className="arm left" d="M17 82Q4 88 6 102" /><path className="arm right" d="M103 82q13 4 13 18" />
    <path d="M24 14h76a6 6 0 0 1 6 6v6H18v-6a6 6 0 0 1 6-6z" fill="#fff" stroke="#0b2152" strokeWidth="3" /><path d="M28 20h70" stroke="#b9c3da" strokeWidth="2" />
    <path className="ribbon" d="M82 14V2h12v24l-6-5-6 5z" fill="#f0b73a" stroke="#0b2152" strokeWidth="3" strokeLinejoin="round" />
    <rect x="15" y="25" width="90" height="102" rx="5" fill="#cf4534" stroke="#0b2152" strokeWidth="3" /><path d="M29 26v100" stroke="#0b2152" strokeWidth="3" /><path d="M16.5 30.5a4 4 0 0 1 4-4h7v99h-7a4 4 0 0 1-4-4z" fill="#9c2d20" />
    <g className="lids"><circle cx="52" cy="64" r="14" fill="#fff" stroke="#0b2152" strokeWidth="3" /><circle cx="84" cy="64" r="14" fill="#fff" stroke="#0b2152" strokeWidth="3" /><g ref={eyes} className="pupils"><circle cx="52" cy="64" r="6" fill="#0b2152" /><circle cx="84" cy="64" r="6" fill="#0b2152" /></g></g>
    {mood === "think" ? <circle cx="68" cy="96" r="5" fill="#0b2152" /> : mood === "puzzled" ? <path d="M58 97q5-6 10 0t10 0" className="mouth" /> : mood === "happy" ? <path d="M54 88h28q-2 18-14 18T54 88z" fill="#0b2152" stroke="#0b2152" strokeWidth="3" strokeLinejoin="round" /> : <path d="M56 90q12 12 24 0" className="mouth" />}
  </svg>;
}

/** One question to a page, with its answer written out word by word. */
function Sheet({ leaf, still, onAsk, onGo }: { leaf: Leaf; still?: boolean; onAsk?: (q: string) => void; onGo?: () => void }) {
  const words = leaf.a?.split(" ") ?? [];
  return <div className="sheet-in" data-still={!!still}>{leaf.q && <h2>{leaf.q}</h2>}
    {leaf.a ? <p className="said" aria-hidden="true">{words.map((w, i) => <span key={i} style={{ animationDelay: `${i * 38}ms` }}>{w} </span>)}</p> : <p className="riffle" aria-hidden="true"><i /><i /><i /></p>}
    {leaf.go && (still ? <span className="ask-go">{leaf.go.label}</span> : <Link className="ask-go" href={leaf.go.href} onClick={onGo} style={{ animationDelay: `${words.length * 38}ms` }}>{leaf.go.label}<ArrowRight size={20} aria-hidden="true" /></Link>)}
    {!!leaf.more?.length && <ul>{leaf.more.map((m, i) => <li key={m} style={{ animationDelay: `${words.length * 38 + i * 80}ms` }}><button type="button" disabled={still} onClick={() => onAsk?.(m)}>{m}</button></li>)}</ul>}</div>;
}

/** A helper on every page. Answers arrive as plain text and are shown as plain text. */
export function Ask() {
  const [stage, setStage] = useState<"shut" | "open" | "closing">("shut"), [leaves, setLeaves] = useState<Leaf[]>([HELLO]), [at, setAt] = useState(0), [gone, setGone] = useState<{ leaf: Leaf; back: boolean; id: number }>();
  const [q, setQ] = useState(""), [mood, setMood] = useState<Mood>("idle"), input = useRef<HTMLInputElement>(null), button = useRef<HTMLButtonElement>(null);
  const here = usePathname().split("/")[1], page = PAGES.includes(here) ? here : undefined;
  const busy = mood === "think", leaf = at || !page ? leaves[at] : INSIDE;
  const wasOpen = useRef(false);
  useEffect(() => { if (stage === "open") input.current?.focus(); else if (stage === "shut" && wasOpen.current) button.current?.focus(); wasOpen.current = stage !== "shut"; }, [stage]);
  useEffect(() => { if (mood !== "happy" && mood !== "puzzled") return; const t = setTimeout(() => setMood("idle"), 2600); return () => clearTimeout(t); }, [mood]);
  const close = () => { setStage("closing"); setTimeout(() => setStage("shut"), matchMedia("(prefers-reduced-motion: reduce)").matches ? 0 : 260); };
  const turn = (back: boolean) => setGone({ leaf, back, id: Date.now() });
  const ask = async (text: string) => {
    const question = text.trim();
    if (!question || busy) return;
    const n = leaves.length;
    turn(false); setQ(""); setMood("think"); setLeaves((l) => [...l, { q: question }]); setAt(n);
    let reply: Leaf;
    try { const [r] = await Promise.all([api<{ answer: string; more: string[]; go?: Leaf["go"] }>("/ask", "POST", { question, page }), wait(650)]); reply = { q: question, a: r.answer, more: r.more, go: r.go }; }
    catch (e) { reply = { q: question, a: (e as { status?: number }).status === 429 ? "That was a lot of questions! Wait a minute, then ask again." : "I can't answer right now. Please try again." }; }
    setLeaves((l) => l.map((x, i) => (i === n ? reply : x))); setMood(reply.more?.length === 0 ? "happy" : "puzzled"); input.current?.focus();
  };
  if (stage === "shut") return <button ref={button} type="button" className="ask-open" onClick={() => setStage("open")}><span>Ask me</span><Booky /></button>;
  return <section className="ask" data-stage={stage} role="dialog" aria-label="Ask about CreatorScout" onKeyDown={(e) => { if (e.key === "Escape") { e.stopPropagation(); close(); } }}>
    <div className="ask-book">
      <div className="ask-top">{at > 0 && !busy ? <button type="button" aria-label="Page before" onClick={() => { turn(true); setAt(at - 1); setMood("idle"); }}><ArrowLeft size={24} /></button> : <span />}<Booky mood={mood} look={q ? q.length : undefined} /><button type="button" aria-label="Close" onClick={close}><X size={24} /></button></div>
      <div className="ask-pages"><div className="sheet" key={at} tabIndex={0} role="group" aria-label="Answer"><Sheet leaf={leaf} onAsk={(m) => void ask(m)} onGo={close} /></div>
        {gone && <div className="sheet turning" key={gone.id} data-back={gone.back} aria-hidden="true" onAnimationEnd={(e) => { if (e.target === e.currentTarget) setGone(undefined); }}><Sheet leaf={gone.leaf} still /></div>}</div>
      <p className="ask-live" role="status">{leaf.a ?? "Thinking"}</p>
      <form onSubmit={(e) => { e.preventDefault(); void ask(q); }}><input ref={input} aria-label="Your question" placeholder="Ask anything" maxLength={300} autoComplete="off" value={q} onChange={(e) => setQ(e.target.value)} /><button type="submit" aria-label="Ask" disabled={busy || !q.trim()}><ArrowUp size={24} /></button></form>
    </div><div className="ask-cover" aria-hidden="true"><strong>Ask me</strong></div>
  </section>;
}
