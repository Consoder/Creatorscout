"use client";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { JobPage, WAITING } from "@/components/jobs";
import { JobLine, running } from "@/components/job";
import { Load } from "@/components/kit";
import { api, useAct, useApi, useMe, useMeta } from "@/lib/api";
import { words } from "@/lib/format";
import type { Campaign } from "@/lib/types";

const SPEAKS: Record<string, string> = { FR: "fr", BE: "fr", CA: "fr", DE: "de", AT: "de", CH: "de", MX: "es", ES: "es", AR: "es", CO: "es", CL: "es", IT: "it", BR: "pt" };
function Choice({ title, options, value, onChange }: { title: string; options: [string, string][]; value: string; onChange: (v: string) => void }) {
  return <fieldset><legend>{title}</legend>{[["", "Any"], ...options].map(([v, l]) => <button key={v} type="button" aria-pressed={v === value} onClick={() => onChange(v)}>{l}</button>)}</fieldset>;
}
export default function Find() {
  const meta = useMeta(), router = useRouter(), act = useAct(), { can } = useMe(), [country, setCountry] = useState(""), [genre, setGenre] = useState(""), [camp, setCamp] = useState<number>();
  const q = `${country && `&country=${country}`}${genre && `&genre=${genre}`}`, hits = useApi<{ total: number }>(`/creators?${WAITING}&limit=1${q}`, { keepPreviousData: false }), n = hits.data?.total;
  const search = useApi<Campaign>(camp ? `/campaigns/${camp}` : null, { refreshInterval: (c?: Campaign) => (!c || running(c.latest_job) ? 1500 : 0) }), busy = running(search.data?.latest_job);
  useEffect(() => { if (camp && !busy) void hits.mutate(); }, [busy, camp]); // eslint-disable-line react-hooks/exhaustive-deps
  /** Searches the public catalogues again, reusing the campaign for this country and story if there is one. */
  const look = async () => { const name = `${meta!.countries[country]}, ${words(genre).toLowerCase()}`; const id = await act(async () => {
    const found = (await api<Campaign[]>("/campaigns")).find((c) => c.name === name && c.status !== "archived") ?? await api<Campaign>("/campaigns", "POST", { name, countries: [country], languages: [SPEAKS[country] ?? "en"], genres: [genre], discovery_limit: 40 });
    await api(`/campaigns/${found.id}/discover`, "POST"); return found.id; }, "Looking for new writers"); if (id) { setCamp(id); await search.mutate(); } };
  return <JobPage n={0}><Load data={meta}>{(m) => <section className="paper pick-story">
    <Choice title="Story" value={genre} onChange={(v) => { setGenre(v); setCamp(undefined); }} options={m.genres.map((g) => [g, words(g)])} />
    <Choice title="Country" value={country} onChange={(v) => { setCountry(v); setCamp(undefined); }} options={Object.entries(m.countries)} />
    {camp && <div className="look">{search.data?.latest_job ? <JobLine job={search.data.latest_job} /> : "Starting"}</div>}
    <footer><p role="status">{n === undefined ? "Counting" : n ? <><b>{n}</b> {n === 1 ? "writer" : "writers"} for you</> : "No writers here yet"}</p>
      {can("member") && country && genre && <button type="button" className={n ? "big soft" : "big"} disabled={busy} onClick={() => void look()}>{busy ? "Looking" : "Look for new ones"}</button>}
      {!!n && <button type="button" className="big" onClick={() => router.push(`/choose${q && `?${q.slice(1)}`}`)}>Show me</button>}</footer></section>}</Load></JobPage>;
}
