import type { Metadata } from "next";
import Link from "next/link";
import { ViewTransition } from "react";
import { Loupe, Padlock, Relay, Riffle } from "@lucasmarkes/hairline/react";
import { Domino } from "@/components/domino";
import { OpenDemo } from "@/components/open-demo";
import { Score } from "@/components/score";
import { Shelf } from "@/components/shelf";
import { Why } from "@/components/why";
import { DEMO_BOOKS } from "@/lib/landing";

export const metadata: Metadata = { title: "CreatorScout: read the author before you write to them" };
const STEPS = [
  [Loupe, "Find", "Pick a market and a genre. CreatorScout searches Wikidata and Open Library for living authors who write there."],
  [Riffle, "Check", "Each fact keeps the link it came from. Anything worked out rather than read is marked as an inference."],
  [Padlock, "Approve", "Drafts open with the author's own work, in their language. Nothing goes out until a manager approves it."],
  [Relay, "Follow", "Replies, meetings and onboarding move through one pipeline. An opt‑out ends contact for good."],
] as const;

export default function Landing() {
  return <ViewTransition name="screen" share="wipe" default="none"><div className="land">
    <header className="land-nav"><Link href="/" className="mark">CreatorScout</Link><nav aria-label="Main"><a href="#why">What is this?</a><a href="#path">How it works</a><a href="#score">The score</a></nav><Link href="/login" className="cta small">Sign in</Link></header>
    <main>
      <section className="hero"><div className="hero-copy"><h1><span>Read the author</span> <span>before you write to them.</span></h1><p>CreatorScout finds fiction writers across markets, checks who they are against public sources, and keeps every conversation in one place.</p><div className="hero-act"><OpenDemo /><a href="#score" className="quiet">See how a score is built</a></div></div>
        <Shelf books={DEMO_BOOKS} fill label="Made-up books by fictional authors" idle={<strong>A sample shelf of French, German and Spanish fiction</strong>} /></section>
      <Why />
      <section id="path" className="path"><h2>From a name in a catalogue to a working relationship</h2><ol>{STEPS.map(([Art, name, text]) => <li key={name}><div className="fig"><Art play intensity={0.8} theme="dark" label={`Line drawing for the ${name.toLowerCase()} step`} /></div><h3>{name}</h3><p>{text}</p></li>)}</ol></section>
      <Score />
    </main>
    <footer className="finale"><div className="close"><h2>The demo runs on real catalogue records.</h2><p>Real authors are only ever researched, never shown as contacted. Every message and reply belongs to a fictional author, and is marked as one.</p><OpenDemo /></div><div className="letters"><Domino className="whole" word="CreatorScout" /><Domino className="half" word="Creator" /><Domino className="half" word="Scout" /></div></footer></div></ViewTransition>;
}
