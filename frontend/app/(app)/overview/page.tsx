"use client";
import Link from "next/link";
import { JobArt, JobNumber, JOBS, WAITING } from "@/components/jobs";
import { playTour } from "@/components/guide";
import { Load, Simulated } from "@/components/kit";
import { Face, HOME, ROLES } from "@/components/roles";
import { useApi, useMe } from "@/lib/api";
import type { Draft, FunnelRow, Message, User } from "@/lib/types";

/** What only an admin looks after. Every number is read live. */
function Desk() {
  const score = useApi<{ active: { version: string } }>("/scoring").data, people = useApi<User[]>("/users").data, steps = useApi<{ funnel: FunnelRow[] }>("/analytics/overview").data?.funnel, log = useApi<unknown[]>("/audit?limit=500").data;
  const last = steps?.at(-1)?.count, tiles = [
    ["/settings", "Scoring", "Choose what makes a good match.", score && `Using ${score.active.version}`],
    ["/settings?tab=people", "People", "See who can do what.", people && `${people.filter((p) => p.active).length} people`],
    ["/analytics", "Numbers", "See how far writers get.", last !== undefined && `${last} joined`],
    ["/settings?tab=audit", "History", "See who did what, and when.", log && (log.length >= 500 ? "500 or more steps" : `${log.length} steps saved`)],
  ] as const;
  return <ul className="desk">{tiles.map(([href, name, say, now]) => <li key={name}><Link href={href}><strong>{name}</strong><span>{say}</span><small>{now || "Counting"}</small></Link></li>)}</ul>;
}

interface Waiting { found: number; waiting: number; drafts: number; replies: number; simulated: boolean }

/** Home looks different for each role: its own colour, its own question, and its own jobs in front.
 *  Of the jobs in front, the one with work waiting furthest along says "Start here". */
export default function Home() {
  const { me } = useMe(), role = me!.role, n = ROLES.findIndex((r) => r.id === role), home = HOME[role];
  const jobs = useApi<Waiting>("/home", { refreshInterval: 20000 });
  return <div className="home" data-role={role}><header className="hello"><Face {...ROLES[n]} n={n} /><div><p>You are the {ROLES[n].name}</p><h1>{home.ask}</h1></div><button type="button" className="watch" onClick={playTour}>Watch how this works</button></header>
    {role === "admin" && <Desk />}
    <Load data={jobs.data} error={jobs.error} retry={() => void jobs.mutate()}>{(w) => {
      const c = [w.found, w.waiting, w.drafts, w.replies];
      const said = [`${c[0]} writers found`, c[1] ? `${c[1]} writers to look at` : "No one is waiting", c[2] ? `${c[2]} letters to read` : "No letters yet", c[3] ? `${c[3]} wrote back` : "No one wrote back yet"];
      const start = role === "viewer" ? 0 : role === "member" ? (c[1] ? 1 : 0) : c[2] ? 2 : role === "manager" ? 3 : c[1] ? 1 : 0;
      const order = JOBS.map((j, i) => ({ ...j, i, mine: home.mine.includes(j.id) })).sort((a, b) => Number(b.mine) - Number(a.mine));
      return <ol className="jobs" data-split={home.mine.length > 0}>{order.map((j) => <li key={j.id} data-mine={j.mine}><Link href={j.href} data-job={j.id} data-start={j.i === start}>{j.i === start && <em>Start here</em>}<JobNumber n={j.i} /><JobArt n={j.i} /><strong>{j.name}</strong><span>{j.say}</span><small>{said[j.i]}{j.i === 3 && w.simulated && <> <Simulated /></>}</small></Link></li>)}</ol>; }}</Load></div>;
}
