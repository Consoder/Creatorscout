"use client";
import { Pagination } from "@astryxdesign/core/Pagination";
import { HStack } from "@astryxdesign/core/Stack";
import { Text } from "@astryxdesign/core/Text";
import { TextInput } from "@astryxdesign/core/TextInput";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { Suspense, useEffect, useState } from "react";
import { CreatorTable } from "@/components/creator-table";
import { Filter, Load, Page, Panel } from "@/components/kit";
import { useApi, useMeta } from "@/lib/api";
import { options, PRIORITY, SOURCE, STAGE, words } from "@/lib/format";
import type { Brief, Campaign } from "@/lib/types";

const SIZE = 50;
function List() {
  const params = useSearchParams(), router = useRouter(), path = usePathname(), meta = useMeta(), camps = useApi<Campaign[]>("/campaigns").data ?? [];
  const get = (k: string) => params.get(k) ?? "", page = Number(get("page")) || 1, [q, setQ] = useState(get("q"));
  const set = (k: string, v: string) => { const n = new URLSearchParams(params); if (v) n.set(k, v); else n.delete(k); if (k !== "page") n.delete("page"); router.replace(`${path}?${n}`, { scroll: false }); };
  useEffect(() => { const t = setTimeout(() => { if (q !== get("q")) set("q", q); }, 250); return () => clearTimeout(t); }, [q]); // eslint-disable-line react-hooks/exhaustive-deps
  const query = new URLSearchParams(params); query.delete("page"); query.set("limit", String(SIZE)); query.set("offset", String((page - 1) * SIZE));
  const { data, error, mutate } = useApi<{ total: number; items: Brief[] }>(`/creators?${query}`);
  const { unscored: _, ...priorities } = PRIORITY;
  return <Page title="Creators" lead="The strip shows points for genre, experience, serial work, market, presence and completeness, in that order.">
    <div className="filters"><TextInput label="Search creators" isLabelHidden type="search" startIcon="search" hasClear width={240} placeholder="Name or title" value={q} onChange={setQ} />
      <Filter label="Campaign" all="All campaigns" width={220} value={get("campaign")} onChange={(v) => set("campaign", v)} options={camps.map((c) => ({ value: String(c.id), label: c.name }))} />
      <Filter label="Country" all="All countries" width={160} value={get("country")} onChange={(v) => set("country", v)} options={[...options(meta?.countries ?? {}), { value: "unknown", label: "Unconfirmed" }]} />
      <Filter label="Genre" all="All genres" width={150} value={get("genre")} onChange={(v) => set("genre", v)} options={(meta?.genres ?? []).map((g) => ({ value: g, label: words(g) }))} />
      <Filter label="Priority" all="All priorities" width={170} value={get("priority")} onChange={(v) => set("priority", v)} options={options(priorities)} />
      <Filter label="Stage" all="All stages" width={170} value={get("stage")} onChange={(v) => set("stage", v)} options={options(STAGE)} />
      <Filter label="Source" all="All sources" width={160} value={get("source")} onChange={(v) => set("source", v)} options={["wikidata", "openlibrary", "googlebooks", "csv", "demo"].map((s) => ({ value: s, label: SOURCE[s] }))} /></div>
    <Load data={data} error={error} retry={mutate}>{(d) => <Panel><CreatorTable rows={d.items} /><HStack justify="between" align="center"><Text type="supporting">{d.total} creators</Text>{d.total > SIZE && <Pagination page={page} pageSize={SIZE} totalItems={d.total} onChange={(p) => set("page", String(p))} />}</HStack></Panel>}</Load></Page>;
}
export default function Creators() { return <Suspense><List /></Suspense>; }
