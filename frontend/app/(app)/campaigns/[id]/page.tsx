"use client";
import { Button } from "@astryxdesign/core/Button";
import { FileInput } from "@astryxdesign/core/FileInput";
import { Link } from "@astryxdesign/core/Link";
import { MetadataList, MetadataListItem } from "@astryxdesign/core/MetadataList";
import { HStack, VStack } from "@astryxdesign/core/Stack";
import { Text } from "@astryxdesign/core/Text";
import { useParams } from "next/navigation";
import { useEffect, useState } from "react";
import { CreatorTable } from "@/components/creator-table";
import { JobLine, running } from "@/components/job";
import { Load, Modal, Page, Panel } from "@/components/kit";
import { api, useAct, useApi, useMe, useMeta } from "@/lib/api";
import { SOURCE, words } from "@/lib/format";
import type { Brief, Campaign } from "@/lib/types";

type Result = { created: number; matched: number; rejected: { row: number; reason: string }[] };
export default function CampaignPage() {
  const { id } = useParams<{ id: string }>(), act = useAct(), { can } = useMe(), meta = useMeta();
  const { data, error, mutate } = useApi<Campaign>(`/campaigns/${id}`, { refreshInterval: (c?: Campaign) => (running(c?.latest_job) ? 1500 : 0) });
  const top = useApi<{ items: Brief[]; total: number }>(`/creators?campaign=${id}&limit=15`);
  const [open, setOpen] = useState(false), [file, setFile] = useState<File | null>(null), [result, setResult] = useState<Result>();
  const progress = `${data?.latest_job?.id}:${data?.latest_job?.status}:${data?.latest_job?.progress}`;
  useEffect(() => { void top.mutate(); }, [progress]); // eslint-disable-line react-hooks/exhaustive-deps
  return <Load data={data} error={error} retry={mutate}>{(c) => <Page title={c.name} lead={<JobLine job={c.latest_job} />} actions={can("member") && c.status !== "archived" && <>
    {can("manager") && <Button variant="ghost" label="Archive" clickAction={async () => { await act(() => api(`/campaigns/${id}/archive`, "POST"), "Campaign archived"); await mutate(); }} />}
    <Button label="Import CSV" onClick={() => { setOpen(true); setResult(undefined); setFile(null); }} />
    <Button label="Research pending" isDisabled={running(c.latest_job) || c.enriched === c.creators} clickAction={async () => { await act(() => api(`/campaigns/${id}/enrich`, "POST")); await mutate(); }} />
    <Button variant="primary" label="Discover authors" isDisabled={running(c.latest_job)} clickAction={async () => { await act(() => api(`/campaigns/${id}/discover`, "POST"), "Discovery started. This can take a few minutes"); await mutate(); }} /></>}>
    <Modal open={open} onClose={() => setOpen(false)} title="Import creators" subtitle="Rows that match an existing creator are linked, not duplicated.">
      {result ? <VStack gap={3}><Text>{result.created} creators added, {result.matched} already known.</Text>{result.rejected.length > 0 && <ul className="rows">{result.rejected.slice(0, 20).map((r, i) => <li key={i}><Text>Row {r.row}: {r.reason}</Text></li>)}</ul>}<HStack justify="end"><Button variant="primary" label="Done" onClick={() => setOpen(false)} /></HStack></VStack>
        : <VStack gap={4}><FileInput label="CSV file" mode="dropzone" accept=".csv,text/csv" maxSize={5_000_000} value={file} onChange={(f) => setFile(Array.isArray(f) ? f[0] ?? null : f)} description="Needs a name column. Optional: country, languages, genres, website, email, works, description, source_url. Separate lists with a semicolon." />
          <HStack justify="end"><Button variant="primary" label="Import creators" isDisabled={!file} clickAction={async () => { const b = new FormData(); b.append("file", file!); const r = await act(() => api<Result>(`/campaigns/${id}/import`, "POST", b)); if (r) { setResult(r); await Promise.all([mutate(), top.mutate()]); } }} /></HStack></VStack>}</Modal>
    <Panel><MetadataList columns="multi"><MetadataListItem label="Countries">{c.countries.map((x) => meta?.countries[x] ?? x).join(", ")}</MetadataListItem><MetadataListItem label="Languages">{c.languages.map((x) => meta?.languages[x] ?? x).join(", ")}</MetadataListItem><MetadataListItem label="Genres">{c.genres.map(words).join(", ") || "Any"}</MetadataListItem><MetadataListItem label="Sources">{c.sources.map((x) => SOURCE[x]).join(", ")}</MetadataListItem><MetadataListItem label="Creators">{`${c.creators} found, ${c.enriched} researched`}</MetadataListItem><MetadataListItem label="High priority">{c.high}</MetadataListItem></MetadataList></Panel>
    <Panel title="Best matches" side={<Link href={`/creators?campaign=${id}`}>See all {c.creators} creators</Link>}><CreatorTable rows={top.data?.items ?? []} empty="Discover authors or import a CSV to fill this campaign." /></Panel></Page>}</Load>;
}
