"use client";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";
import { JobPage, Nothing } from "@/components/jobs";
import { Fictional, Load, Translate } from "@/components/kit";
import { api, useAct, useApi, useMe } from "@/lib/api";
import type { Draft } from "@/lib/types";

function Letter({ d, at, of, next, done, refresh, mode }: { d: Draft; at: number; of: number; next: () => void; done: () => Promise<unknown>; refresh: () => Promise<unknown>; mode?: string }) {
  const { can } = useMe(), act = useAct(), [own, setOwn] = useState(false), has = !!d.english_body && !d.translation_stale, english = has && !own, made = d.creator.first_source === "demo";
  // Practice sending is only for made-up writers. A real person is never recorded as written to unless an email really leaves.
  const real = mode !== "simulated", sends = real ? d.creator.contact_status === "verified" : made;
  const yes = async () => { await act(async () => { await api(`/drafts/${d.id}/approve`, "POST"); if (sends) await api(`/drafts/${d.id}/send`, "POST"); }, real && sends ? `Sent to ${d.creator.name}` : sends ? "Practice send. Nobody was contacted" : `Approved. Not sent to ${d.creator.name}`); await done(); };
  return <section className="paper letter" aria-label="Letter"><header><h2>To {d.creator.name}</h2>{made && <Fictional />}{d.language !== "en" && <Translate english={has} own={own} onSwap={() => setOwn(!own)} onAsk={can("member") ? async () => { await act(() => api(`/drafts/${d.id}/translate`, "POST")); await refresh(); } : undefined} />}</header>
    <div className="letter-body" tabIndex={0} role="group" aria-label="Message" lang={english ? "en" : d.language}><h3>{(english && d.english_subject) || d.subject}</h3>{(english && d.english_body) || d.body}</div>
    <footer><span>{at + 1} of {of}</span>{can("member") && <Link href={`/outreach?draft=${d.id}`}>Change the words</Link>}<button type="button" className={can("manager") ? "big soft" : "big"} onClick={next}>{can("manager") ? "Skip" : "Next letter"}</button>{can("manager") && mode && <button type="button" className="big" onClick={() => void yes()}>{sends ? "Yes, send it" : "Yes, it is good"}</button>}</footer></section>;
}
function Pile() {
  const asked = Number(useSearchParams().get("draft")), [at, setAt] = useState<number>(), { data, error, mutate } = useApi<Draft[]>("/drafts?status=pending", { refreshInterval: 15000 }), mode = useApi<{ mode: string }>("/outreach/status").data?.mode;
  return <JobPage n={2}><Load data={data} error={error} retry={mutate}>{(rows) => { const i = Math.min(at ?? Math.max(0, rows.findIndex((d) => d.id === asked)), rows.length - 1), d = rows[i];
    return d ? <Letter key={d.id} d={d} at={i} of={rows.length} mode={mode} refresh={mutate} next={() => setAt((i + 1) % rows.length)} done={async () => { setAt(i); await mutate(); }} /> : <Nothing title="No letters to read" text="Say yes to a writer and their letter gets written." href="/choose" label="Go to Choose" />; }}</Load></JobPage>;
}
export default function Letters() { return <Suspense><Pile /></Suspense>; }
