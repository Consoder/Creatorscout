import { JobArt, JobNumber, JOBS } from "./jobs";
import { OpenDemo } from "./open-demo";

const INK = "#0b2152", RED = "#d9503f", GREEN = "#1f7a63", GOLD = "#e0a526", BLUE = "#3d4fa3", SKY = "#a9c3ff";
const Person = ({ x, y, coat, hair, flip = false }: { x: number; y: number; coat: string; hair: string; flip?: boolean }) => <g transform={`translate(${x} ${y})${flip ? " scale(-1 1)" : ""}`}>
  <path d="M-36 76v-20a36 36 0 0 1 72 0v20z" fill={coat} /><circle r="23" cy="-6" fill="#f3c9a5" /><path d="M-24 -4a24 24 0 0 1 47 -8q-12 4 -22 -4q-8 10 -25 12z" fill={hair} /><circle cx="2" cy="-3" r="2.4" fill={INK} /><circle cx="14" cy="-3" r="2.4" fill={INK} /></g>;
const Paper = ({ x, y, r, c }: { x: number; y: number; r: number; c: string }) => <g transform={`translate(${x} ${y}) rotate(${r})`}><g className="bob" style={{ animationDelay: `${-x / 60}s` }}><rect x="-19" y="-25" width="38" height="50" rx="2" fill="#fff" stroke={INK} strokeWidth="2" /><path d="M-11 -14h22M-11 -4h22M-11 6h13" stroke={c} strokeWidth="4" strokeLinecap="round" /></g></g>;

/** Someone lost among loose notes. */
const Lost = () => <><Paper x={42} y={58} r={-16} c={RED} /><Paper x={98} y={36} r={11} c={BLUE} /><Paper x={226} y={38} r={-9} c={GREEN} /><Paper x={280} y={64} r={17} c={GOLD} /><Paper x={38} y={138} r={12} c={GREEN} /><Paper x={284} y={142} r={-13} c={RED} /><Person x={160} y={112} coat={BLUE} hair="#5b3420" /><path d="M150 117q10 -7 18 0" stroke={INK} strokeWidth="2.6" fill="none" strokeLinecap="round" /><text x="160" y="62" textAnchor="middle" fontSize="40" fontWeight="700" fill={RED}>?</text></>;
/** One shelf, and the right book lifted out of it. */
const Found = () => <>{[[38, 92, GREEN], [70, 110, GOLD], [102, 84, BLUE], [180, 100, GREEN], [212, 88, BLUE], [244, 112, GOLD]].map(([x, h, c]) => <g key={x}><rect x={x as number} y={170 - (h as number)} width="28" height={h as number} rx="2" fill={c as string} /><path d={`M${x} ${184 - (h as number)}h28`} stroke="#fff" strokeOpacity=".6" strokeWidth="3" /></g>)}
  <g className="pull"><rect x="136" y="44" width="38" height="112" rx="2" fill={RED} /><path d="M155 72l5 10 11 2 -8 8 2 11 -10 -5 -10 5 2 -11 -8 -8 11 -2z" fill="#fff" /></g><path d="M22 171h276" stroke={INK} strokeWidth="4" strokeLinecap="round" /><g className="bob"><circle cx="155" cy="86" r="40" fill="none" stroke={INK} strokeWidth="6" /><path d="M184 115l30 32" stroke={INK} strokeWidth="10" strokeLinecap="round" /></g></>;
/** Two people, one letter. */
const Meet = () => <><Person x={62} y={100} coat={GREEN} hair="#1d1d26" /><Person x={258} y={100} coat={RED} hair="#8a4b22" flip /><path d="M54 106q9 8 17 0M249 106q9 8 17 0" stroke={INK} strokeWidth="2.6" fill="none" strokeLinecap="round" /><path d="M104 66q56 -44 112 0" stroke={SKY} strokeWidth="4" strokeDasharray="2 11" strokeLinecap="round" fill="none" /><g className="post"><rect x="132" y="62" width="56" height="38" rx="3" fill="#fff" stroke={INK} strokeWidth="3" /><path d="M134 65l26 19 26 -19" fill="none" stroke={INK} strokeWidth="3" /><circle cx="160" cy="89" r="6" fill={RED} /></g></>;

const STORY = [
  [Lost, "The problem", "Story apps need people who write stories. Looking for them one by one is slow and messy."],
  [Found, "What I made", "CreatorScout. You say what kind of story you want. It finds writers and puts the best match first."],
  [Meet, "Who it helps", "Story teams meet the right writers. Writers get a kind letter about their own books."],
] as const;
/** The whole project in words a child can read. */
export function Why() {
  return <section id="why" className="why"><h2><span>Stories need writers.</span> <span>I made a way to find them.</span></h2>
    <ol className="why-story">{STORY.map(([Art, name, text]) => <li key={name}><svg viewBox="0 0 320 178" aria-hidden="true"><Art /></svg><h3>{name}</h3><p>{text}</p></li>)}</ol>
    <div className="why-use"><div><h3>How to use it</h3><OpenDemo /></div><ol>{JOBS.map((j, i) => <li key={j.id}><JobArt n={i} /><div><h4><JobNumber n={i} /> {j.name}</h4><p>{j.say}</p></div></li>)}</ol></div></section>;
}
