"use client";
import { Button } from "@astryxdesign/core/Button";
import { EmptyState } from "@astryxdesign/core/EmptyState";
import { Link } from "@astryxdesign/core/Link";
import { MultiSelector } from "@astryxdesign/core/MultiSelector";
import { NumberInput } from "@astryxdesign/core/NumberInput";
import { Selector } from "@astryxdesign/core/Selector";
import { HStack, VStack } from "@astryxdesign/core/Stack";
import { Table, wide } from "@/components/table";
import { Text } from "@astryxdesign/core/Text";
import { TextInput } from "@astryxdesign/core/TextInput";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { JobLine } from "@/components/job";
import { Load, Modal, Page, Panel } from "@/components/kit";
import { api, useAct, useApi, useMe, useMeta } from "@/lib/api";
import { options, words } from "@/lib/format";
import type { Campaign } from "@/lib/types";

function NewCampaign({ onClose }: { onClose: () => void }) {
  const meta = useMeta(), act = useAct(), router = useRouter();
  const sources = useApi<{ id: string; name: string; ready: boolean }[]>("/sources").data ?? [];
  const [f, setF] = useState({ name: "", countries: [] as string[], languages: [] as string[], genres: [] as string[], creator_type: "any", sources: ["wikidata", "openlibrary"], discovery_limit: 100 });
  const set = (p: Partial<typeof f>) => setF({ ...f, ...p });
  if (!meta) return null;
  return <Modal open onClose={onClose} title="New campaign" subtitle="Choose the market and genres. Scores are measured against these targets." width={560}>
    <TextInput label="Name" width="100%" value={f.name} onChange={(name) => set({ name })} placeholder="German thriller authors" />
    <HStack gap={3}><MultiSelector label="Countries" width="100%" triggerDisplay="labels" options={options(meta.countries)} value={f.countries} onChange={(countries) => set({ countries })} /><MultiSelector label="Languages" width="100%" triggerDisplay="labels" options={options(meta.languages)} value={f.languages} onChange={(languages) => set({ languages })} /></HStack>
    <MultiSelector label="Genres" width="100%" triggerDisplay="labels" options={meta.genres.map((g) => ({ value: g, label: words(g) }))} value={f.genres} onChange={(genres) => set({ genres })} />
    <HStack gap={3}><Selector label="Creator type" width="100%" value={f.creator_type} onChange={(v) => set({ creator_type: v ?? "any" })} options={[{ value: "any", label: "Any fiction author" }, { value: "novelist", label: "Novelists" }, { value: "screenwriter", label: "Screenwriters" }, { value: "childrens", label: "Children's writers" }]} /><NumberInput label="Most creators to find" width="100%" min={5} max={500} isIntegerOnly value={f.discovery_limit} onChange={(discovery_limit) => set({ discovery_limit })} /></HStack>
    <MultiSelector label="Sources" width="100%" triggerDisplay="labels" value={f.sources} onChange={(v) => set({ sources: v })} options={sources.map((s) => ({ value: s.id, label: s.ready ? s.name : `${s.name} (needs an API key)`, disabled: !s.ready }))} />
    <HStack justify="end" gap={2}><Button label="Cancel" onClick={onClose} /><Button variant="primary" label="Create campaign" clickAction={async () => { const c = await act(() => api<Campaign>("/campaigns", "POST", f), "Campaign created"); if (c) router.push(`/campaigns/${c.id}`); }} /></HStack>
  </Modal>;
}

export default function Campaigns() {
  const { data, error, mutate } = useApi<Campaign[]>("/campaigns", { refreshInterval: 8000 }), meta = useMeta(), { can } = useMe(), [open, setOpen] = useState(false);
  return <Page title="Campaigns" lead="Each campaign searches public catalogues for authors in the markets you choose." actions={can("member") && <Button variant="primary" label="New campaign" onClick={() => setOpen(true)} />}>
    {open && <NewCampaign onClose={() => setOpen(false)} />}
    <Load data={data} error={error} retry={mutate}>{(rows) => <Panel><Table data={rows} idKey="id" hasHover emptyState={<EmptyState title="No campaigns yet" description="Create one to start discovering authors." />} columns={[
      { key: "name", header: "Campaign", width: wide(2), renderCell: (c: Campaign) => <VStack><Link href={`/campaigns/${c.id}`} weight="semibold">{c.name}</Link>{c.status === "archived" && <Text type="supporting">Archived</Text>}</VStack> },
      { key: "countries", header: "Market", renderCell: (c: Campaign) => c.countries.map((x) => meta?.countries[x] ?? x).join(", ") },
      { key: "genres", header: "Genres", width: wide(1.6, 140), renderCell: (c: Campaign) => c.genres.map(words).join(", ") || "Any" },
      { key: "creators", header: "Creators", align: "end" }, { key: "enriched", header: "Researched", align: "end" }, { key: "high", header: "High priority", align: "end" },
      { key: "latest_job", header: "Last run", width: wide(2.4, 220), renderCell: (c: Campaign) => <JobLine job={c.latest_job} /> }]} /></Panel>}</Load></Page>;
}
