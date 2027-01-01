import Link from "next/link";
import type { Brief } from "@/lib/types";

/** The whole product is these four jobs, always in this order, with the same word, colour and picture everywhere. */
export const JOBS = [
  { id: "find", href: "/find", name: "Find", ask: "What kind of story do you want?", say: "Say what kind of story you want." },
  { id: "choose", href: "/choose", name: "Choose", ask: "Do you like this writer?", say: "Say yes to the writers you like." },
  { id: "send", href: "/letters", name: "Send", ask: "Is this letter good?", say: "Check the letter. Say yes." },
  { id: "read", href: "/replies", name: "Read", ask: "What did they say?", say: "See who wrote back." },
] as const;
const INK = "#0b2152";
const ART = [
  <g key="f"><path d="M22 92h116" stroke={INK} strokeWidth="5" strokeLinecap="round" />{[[30, 46, "#1f7f68"], [50, 60, "#f0b73a"], [92, 52, "#3d4fa3"], [112, 64, "#f08a4b"]].map(([x, h, c]) => <rect key={x} x={x} y={90 - Number(h)} width="18" height={h} rx="2" fill={String(c)} />)}<rect x="71" y="24" width="18" height="66" rx="2" fill="#cf4636" /><circle cx="80" cy="46" r="25" fill="#ffffff55" stroke={INK} strokeWidth="6" /><path d="M98 64l20 21" stroke={INK} strokeWidth="9" strokeLinecap="round" /></g>,
  <g key="c">{[[30, "#3d4fa3"], [104, "#1f7f68"]].map(([x, c]) => <rect key={x} x={x} y="36" width="30" height="46" rx="3" fill={String(c)} opacity=".45" />)}<rect x="60" y="18" width="44" height="66" rx="3" fill="#cf4636" /><path d="M82 64c-22-13-15-30-5-28q4 1 5 6q1-5 5-6c10-2 17 15-5 28z" fill="#fff" /><path d="M22 92h116" stroke={INK} strokeWidth="5" strokeLinecap="round" /></g>,
  <g key="s"><rect x="34" y="30" width="92" height="60" rx="5" fill="#fff" stroke={INK} strokeWidth="5" /><path d="M37 34l43 32 43-32" fill="none" stroke={INK} strokeWidth="5" strokeLinejoin="round" /><circle cx="122" cy="30" r="17" fill="#1f7f68" /><path d="M114 30l6 7 11-13" fill="none" stroke="#fff" strokeWidth="5" strokeLinecap="round" strokeLinejoin="round" /></g>,
  <g key="r"><path d="M30 20h82a9 9 0 0 1 9 9v32a9 9 0 0 1-9 9H60L42 86V70H30a9 9 0 0 1-9-9V29a9 9 0 0 1 9-9z" fill="#fff" stroke={INK} strokeWidth="5" strokeLinejoin="round" /><circle cx="56" cy="40" r="4.5" fill={INK} /><circle cx="86" cy="40" r="4.5" fill={INK} /><path d="M56 52q15 12 30 0" stroke={INK} strokeWidth="5" fill="none" strokeLinecap="round" /></g>,
];
export const JobArt = ({ n }: { n: number }) => <svg viewBox="12 6 136 96" aria-hidden="true">{ART[n]}</svg>;
export const JobNumber = ({ n }: { n: number }) => <b className="job-n" data-job={JOBS[n].id} aria-hidden="true">{n + 1}</b>;

/** One question, one thing to look at, and the answer buttons always in the same place. */
export function JobPage({ n, children }: { n: number; children: React.ReactNode }) {
  const next = JOBS[n + 1];
  return <div className="job" data-job={JOBS[n].id}><header><JobNumber n={n} /><h1>{JOBS[n].ask}</h1></header>{children}
    <nav aria-label="Other jobs">{n > 0 ? <Link href={JOBS[n - 1].href}>Back to {JOBS[n - 1].name}</Link> : <Link href="/overview">Back to Home</Link>}{next ? <Link href={next.href}>Go to {next.name}</Link> : <Link href="/overview">Go to Home</Link>}</nav></div>;
}
export const Nothing = ({ title, text, href, label }: { title: string; text: string; href: string; label: string }) => <section className="paper done"><h2>{title}</h2><p>{text}</p><Link className="big" href={href}>{label}</Link></section>;

/** The writers waiting for a yes or no, best match first. */
export const WAITING = "stage=researching&priority=high,medium,low";
const join = (a: string[]) => a.length < 2 ? a.join("") : `${a.slice(0, -1).join(", ")} and ${a[a.length - 1]}`;
export const stories = (c: Brief) => `${join(c.genres.slice(0, 3).map((g) => g.replace(/_/g, " ")))} stories`.trim();
