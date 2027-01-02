"use client";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";
import { Cover } from "@/components/cover";
import { JobPage, Nothing, stories, WAITING } from "@/components/jobs";
import { Fictional, Load } from "@/components/kit";
import { api, useAct, useApi, useMe, useMeta } from "@/lib/api";
import type { Brief } from "@/lib/types";

const MATCH: Record<string, string> = { high: "Great match", medium: "Good match", low: "Small match" };
function One() {
  const p = useSearchParams(), only = ["country", "genre"].map((k) => p.get(k) && `&${k}=${encodeURIComponent(p.get(k)!)}`).filter(Boolean).join(""), [at, setAt] = useState(0), { can } = useMe(), act = useAct(), meta = useMeta();
  const { data, error, mutate } = useApi<{ total: number; items: Brief[] }>(`/creators?${WAITING}&limit=200${only}`);
  return <JobPage n={1}><Load data={data} error={error} retry={mutate}>{({ items }) => { const i = Math.min(at, items.length - 1), c = items[i]; if (!c) return <Nothing title="All done" text="No more writers to look at here." href="/letters" label="Go to Send" />;
    const next = () => setAt((i + 1) % items.length);
    return <section className="paper writer" key={c.id}><Cover c={c} /><div><h2>{c.name}</h2>{c.first_source === "demo" && <p><Fictional /></p>}
      <ul>{c.genres.length > 0 && <li>Writes {stories(c)}</li>}{c.country && <li>From {meta?.countries[c.country] ?? c.country}</li>}{c.cover && <li>Wrote <cite>{c.cover.title}</cite></li>}</ul>
      <p className="match" data-match={c.priority}>{MATCH[c.priority ?? ""] ?? "New"}</p><Link href={`/creators/${c.id}`}>More about them</Link></div>
      <footer><span>{i + 1} of {items.length}</span><button type="button" className={can("member") ? "big soft" : "big"} onClick={next}>{can("member") ? "Skip" : "Next writer"}</button>
        {can("member") && <button type="button" className="big" onClick={() => { const gone = (d?: { total: number; items: Brief[] }) => ({ total: (d?.total ?? 1) - 1, items: d?.items.filter((x) => x.id !== c.id) ?? [] });
          // The next writer shows at once. If the server says no, this one comes back.
          void act(() => mutate(async (d) => { await api(`/creators/${c.id}/stage`, "POST", { stage: "qualified" }); return gone(d); }, { optimisticData: gone, rollbackOnError: true }), `Yes to ${c.name}. Their letter is being written`); }}>Yes, I like them</button>}</footer></section>; }}</Load></JobPage>;
}
export default function Choose() { return <Suspense><One /></Suspense>; }
