"use client";
import { Button } from "@astryxdesign/core/Button";
import { HStack, VStack } from "@astryxdesign/core/Stack";
import { Tab, TabList } from "@astryxdesign/core/TabList";
import { Text } from "@astryxdesign/core/Text";
import { useState } from "react";
import { Empty } from "@/components/empty";
import { CreatorTable } from "@/components/creator-table";
import { CreatorLink, Load, Page, Panel } from "@/components/kit";
import { api, useAct, useApi, useMe, useMeta } from "@/lib/api";
import { SOURCE, words } from "@/lib/format";
import { wide } from "@/components/table";
import type { Brief } from "@/lib/types";

const TABS: [string, string, string][] = [["review", "Ready to review", "stage=researching&priority=high,medium,low"], ["verify", "Needs verification", "priority=needs_verification&stage=researching"], ["pending", "Waiting for research", "research=pending"], ["failed", "Failed", "research=failed"]];
type Pair = { id: number; similarity: number; reason: string; a: Brief; b: Brief };

function Duplicates() {
  const { data, error, mutate } = useApi<Pair[]>("/duplicates"), act = useAct(), { can } = useMe(), meta = useMeta();
  return <Load data={data} error={error} retry={mutate}>{(rows) => rows.length ? <VStack gap={3}>{rows.map((p) => <Panel key={p.id} title={p.reason} side={can("member") && <Button size="sm" label="Different people" clickAction={async () => { await act(() => api(`/duplicates/${p.id}/distinct`, "POST"), "Kept as two creators"); await mutate(); }} />}>
    <HStack gap={6} wrap="wrap">{[p.a, p.b].map((c) => <VStack key={c.id} gap={1} width={340}><CreatorLink c={c} /><Text>{c.description ?? "No description"}</Text><Text type="supporting">{[c.country ? meta?.countries[c.country] : "Country unconfirmed", c.genres.slice(0, 2).map(words).join(", "), `from ${SOURCE[c.first_source]}`].filter(Boolean).join(", ")}</Text>{can("manager") && <HStack><Button size="sm" label="Merge and keep this one" clickAction={async () => { await act(() => api(`/duplicates/${p.id}/merge?keep=${c.id}`, "POST"), `Merged into ${c.name}`); await mutate(); }} /></HStack>}</VStack>)}</HStack></Panel>)}</VStack> : <Panel><Empty art="loupe" title="No possible duplicates" description="Lookalike records from imports and new sources appear here." /></Panel>}</Load>;
}
function Queue({ query }: { query: string }) {
  const { data, error, mutate } = useApi<{ total: number; items: Brief[] }>(`/creators?${query}&limit=100`), act = useAct(), { can } = useMe();
  return <Load data={data} error={error} retry={mutate}>{(d) => <Panel side={`${d.total} creators${d.total > 100 ? ", best 100 shown" : ""}`}><CreatorTable rows={d.items} stage={false} empty="Nothing is waiting here." extra={can("member") ? [{ key: "act", header: "", width: wide(1.1, 110), align: "end", renderCell: (c: Brief) => c.research_status !== "enriched" ? <Button size="sm" label="Research" clickAction={async () => { await act(() => api("/creators/enrich", "POST", { creator_ids: [c.id] }), "Research started"); await mutate(); }} /> : c.stage === "researching" ? <Button size="sm" label="Qualify" clickAction={async () => { await act(() => api(`/creators/${c.id}/stage`, "POST", { stage: "qualified" }), `${c.name} qualified. A draft is being written`); await mutate(); }} /> : null }] : []} /></Panel>}</Load>;
}
export default function ResearchQueue() {
  const [tab, setTab] = useState("review");
  return <Page title="Research queue" lead="A person decides who is worth approaching. Scores only suggest the order."><TabList value={tab} onChange={setTab} hasDivider>{[...TABS, ["duplicates", "Possible duplicates"]].map(([v, l]) => <Tab key={v} value={v} label={l} />)}</TabList>
    {tab === "duplicates" ? <Duplicates /> : <Queue key={tab} query={TABS.find((t) => t[0] === tab)![2]} />}</Page>;
}
