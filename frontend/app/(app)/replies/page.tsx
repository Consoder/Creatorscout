"use client";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { JobPage, Nothing } from "@/components/jobs";
import { Fictional, Load, Simulated, Translate } from "@/components/kit";
import { api, useAct, useApi, useMe } from "@/lib/api";
import type { Brief, Draft, Message } from "@/lib/types";

const SAID: Record<string, [string, string]> = { interested: ["They like the idea!", "yes"], requests_info: ["They want to know more.", "ask"], requests_meeting: ["They want to talk to you.", "yes"], not_interested: ["They said no.", "no"], wrong_contact: ["This is the wrong person.", "no"], opt_out: ["Do not write to them again.", "no"] };
export default function Replies() {
  const { data, error, mutate } = useApi<{ creator: Brief; last: Message }[]>("/conversations"), [at, setAt] = useState(0), [own, setOwn] = useState(false), { can } = useMe(), act = useAct(), router = useRouter();
  return <JobPage n={3}><Load data={data} error={error} retry={mutate}>{(all) => { const rows = all.filter((r) => r.last.direction === "in"), i = Math.min(at, rows.length - 1), r = rows[i];
    if (!r) return <Nothing title="No one wrote back yet" text="Answers show up here." href="/letters" label="Go to Send" />;
    const { creator: c, last: m } = r, [said, mood] = SAID[m.category ?? ""] ?? ["It is not clear. Read it.", "ask"], answer = can("member") && !c.suppressed && ["replied", "interested", "meeting", "onboarding"].includes(c.stage);
    return <section className="paper reply" key={m.id}><header><h2>{c.name}</h2>{c.first_source === "demo" && <Fictional />}{m.simulated && <Simulated />}</header><p className="said" data-mood={mood}>{said}</p><blockquote lang={m.english && !own ? "en" : undefined}>{(!own && m.english) || m.body}</blockquote>
      {m.english !== m.body && <Translate english={!!m.english} own={own} onSwap={() => setOwn(!own)} onAsk={can("member") ? async () => { await act(() => api(`/conversations/messages/${m.id}/translate`, "POST")); await mutate(); } : undefined} />}
      <footer><span>{i + 1} of {rows.length}</span><Link href={`/conversations?creator=${c.id}`}>See the whole chat</Link><button type="button" className={answer ? "big soft" : "big"} onClick={() => { setAt((i + 1) % rows.length); setOwn(false); }}>Next answer</button>
        {answer && <button type="button" className="big" onClick={async () => { const d = await act(() => api<Draft>("/drafts", "POST", { creator_id: c.id, kind: "reply" }), "Your answer is written. Read it"); if (d) router.push(`/letters?draft=${d.id}`); }}>Write back</button>}</footer></section>; }}</Load></JobPage>;
}
