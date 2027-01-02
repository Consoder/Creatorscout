"use client";
import { Badge } from "@astryxdesign/core/Badge";
import { Banner } from "@astryxdesign/core/Banner";
import { Button } from "@astryxdesign/core/Button";
import { CheckboxInput } from "@astryxdesign/core/CheckboxInput";
import { Link } from "@astryxdesign/core/Link";
import { MetadataList, MetadataListItem } from "@astryxdesign/core/MetadataList";
import { MultiSelector } from "@astryxdesign/core/MultiSelector";
import { Selector } from "@astryxdesign/core/Selector";
import { HStack, VStack } from "@astryxdesign/core/Stack";
import { Tab, TabList } from "@astryxdesign/core/TabList";
import { Table, wide } from "@/components/table";
import { Text } from "@astryxdesign/core/Text";
import { TextInput } from "@astryxdesign/core/TextInput";
import { useParams, useRouter } from "next/navigation";
import { useEffect, useMemo, useState } from "react";
import { Bar, Ext, Load, Modal, Page, Panel, Priority, Simulated, Stage } from "@/components/kit";
import { Shelf } from "@/components/shelf";
import { workBooks } from "@/lib/shelf";
import { api, useAct, useApi, useMe, useMeta } from "@/lib/api";
import { ago, author, options, SOURCE, STAGE, words } from "@/lib/format";
import type { Draft, Profile, Source, Work } from "@/lib/types";

function Verify({ c, onClose, onSaved }: { c: Profile; onClose: () => void; onSaved: () => unknown }) {
  const meta = useMeta(), act = useAct();
  const [f, setF] = useState({ country: c.country, languages: c.languages, genres: c.genres, website: c.website ?? "", contact_email: c.contact_email ?? "", source_url: "", verified: true });
  const set = (p: Partial<typeof f>) => setF({ ...f, ...p });
  return <Modal open onClose={onClose} title={`Check ${c.name}`} subtitle="Correct anything that is wrong and say where you confirmed it. The score updates straight away.">
    <Selector label="Country" width="100%" value={f.country ?? undefined} onChange={(v) => set({ country: v })} options={options(meta?.countries ?? {})} />
    <MultiSelector label="Writes in" width="100%" triggerDisplay="labels" value={f.languages} onChange={(languages) => set({ languages })} options={options(meta?.languages ?? {})} />
    <MultiSelector label="Genres" description="The first one counts as the primary genre." width="100%" triggerDisplay="labels" value={f.genres} onChange={(genres) => set({ genres })} options={(meta?.genres ?? []).map((g) => ({ value: g, label: words(g) }))} />
    <TextInput label="Website" width="100%" isOptional value={f.website} onChange={(website) => set({ website })} />
    <TextInput label="Public contact email" type="email" width="100%" isOptional value={f.contact_email} onChange={(contact_email) => set({ contact_email })} description="Only an address the author publishes for professional contact." />
    <TextInput label="Where you confirmed this" width="100%" isRequired placeholder="https://" value={f.source_url} onChange={(source_url) => set({ source_url })} />
    <CheckboxInput label="Mark this profile as verified" value={f.verified} onChange={(verified) => set({ verified })} />
    <HStack justify="end" gap={2}><Button label="Cancel" onClick={onClose} /><Button variant="primary" label="Save changes" isDisabled={!f.source_url.trim()} clickAction={async () => {
      const same = (a: unknown, b: unknown) => JSON.stringify(a) === JSON.stringify(b);
      const body = { source_url: f.source_url, verified: f.verified || undefined, country: f.country !== c.country ? f.country : undefined, languages: same(f.languages, c.languages) ? undefined : f.languages, genres: same(f.genres, c.genres) ? undefined : f.genres,
        website: f.website && f.website !== c.website ? f.website : undefined, contact_email: f.contact_email && f.contact_email !== c.contact_email ? f.contact_email : undefined };
      if (await act(() => api(`/creators/${c.id}`, "PATCH", body), "Changes saved")) { await onSaved(); onClose(); }
    }} /></HStack></Modal>;
}

const SURE: Record<string, string> = { identity: "Who they are", nationality: "Country", genre: "Story type", publications: "Books", contact: "Email" };
const LEVEL = { high: "Sure", medium: "Quite sure", low: "Not sure", unknown: "Not known" };
/** Real letters only go to an address that a person has checked. */
function Contact({ id, onSaved }: { id: number; onSaved: () => unknown }) {
  const [open, setOpen] = useState(false), [url, setUrl] = useState(""), act = useAct();
  const save = async (status: string) => { if (await act(() => api(`/creators/${id}/contact`, "POST", { status, source_url: url || undefined }), status === "verified" ? "Address confirmed" : "Marked as not working")) { setOpen(false); await onSaved(); } };
  return <div><Button size="sm" label="Check this address" onClick={() => setOpen(true)} /><Modal open={open} onClose={() => setOpen(false)} title="Is this address right?" subtitle="Real letters only go to an address that a person has checked."><TextInput label="Where you saw it" width="100%" placeholder="https://" value={url} onChange={setUrl} /><HStack justify="end" gap={2}><Button label="It does not work" clickAction={() => save("invalid")} /><Button variant="primary" label="Yes, it is right" isDisabled={url.trim().length < 3} clickAction={() => save("verified")} /></HStack></Modal></div>;
}

function Research({ c }: { c: Profile }) {
  const index = new Map(c.sources.map((s, i) => [s.id, { s, n: i + 1 }])), act = useAct(), [lang, setLang] = useState(""), [text, setText] = useState("");
  return <VStack gap={4}><Panel title="Summary" side={author(c.research.generated_by)}>{c.summary ? <><Text as="p">{text || c.summary}</Text><HStack gap={2} align="end"><Selector label="Translate into" isLabelHidden placeholder="Translate into" width={170} size="sm" value={lang || undefined} onChange={(v) => setLang(v ?? "")} options={[{ value: "en", label: "English" }, { value: "fr", label: "French" }, { value: "de", label: "German" }, { value: "es", label: "Spanish" }]} /><Button size="sm" label="Translate" isDisabled={!lang} clickAction={async () => { const r = await act(() => api<{ text: string }>(`/creators/${c.id}/translate?language=${lang}`, "POST")); if (r) setText(r.text); }} />{text && <Button size="sm" variant="ghost" label="Show original" onClick={() => setText("")} />}</HStack></> : <Text color="secondary">This creator has not been researched yet.</Text>}</Panel>
    <Panel title="What we know" side="Numbers link to the evidence">{c.research.claims?.length ? <ul className="rows">{c.research.claims.map((x, i) => <li key={i}><HStack gap={3} justify="between" align="start"><Text>{x.text} {x.evidence_ids.map((id) => { const e = index.get(id); return e && <span key={id}><Ext href={e.s.url}>{`[${e.n}]`}</Ext> </span>; })}</Text><span className="keep"><Badge variant={x.kind === "fact" ? "green" : "orange"} label={x.kind === "fact" ? "Sourced" : "Inference"} /></span></HStack></li>)}</ul> : <Text color="secondary">No findings yet.</Text>}
      {!!c.research.missing?.length && <Banner status="warning" title={`Still missing: ${c.research.missing.join(", ")}`} />}{c.research_error && <Banner status="warning" title="Some sources could not be read" description={c.research_error} />}</Panel></VStack>;
}

export default function CreatorPage() {
  const { id } = useParams<{ id: string }>(), router = useRouter(), act = useAct(), { can } = useMe(), meta = useMeta();
  const { data, error, mutate } = useApi<Profile>(`/creators/${id}`, { refreshInterval: 10000 });
  const [tab, setTab] = useState("research"), [edit, setEdit] = useState(false);
  useEffect(() => { if (data?.merged_into_id && !data.name) router.replace(`/creators/${data.merged_into_id}`); }, [data, router]);
  const works = data?.works, count = works?.length, books = useMemo(() => workBooks(works ?? []), [count, id]); // eslint-disable-line react-hooks/exhaustive-deps
  const stage = async (s: string) => { await act(() => api(`/creators/${id}/stage`, "POST", { stage: s }), s === "qualified" ? "Qualified. A draft is being written" : `Moved to ${STAGE[s].toLowerCase()}`); await mutate(); };
  return <Load data={data?.name || !data ? data : undefined} error={error} retry={mutate}>{(c) => { const score = c.scores[0]; return <Page title={c.name} lead={c.description} actions={can("member") && <>
    <Button label="Check details" onClick={() => setEdit(true)} />
    <Button label={c.research_status === "enriched" ? "Research again with AI" : "Research with AI"} clickAction={async () => { await act(() => api("/creators/enrich", "POST", { creator_ids: [c.id] }), "Research started. It can take a minute"); }} />
    {c.stage === "qualified" && !c.drafts.some((d) => d.status === "pending") && <Button label="Write a draft" clickAction={async () => { if (await act(() => api<Draft>("/drafts", "POST", { creator_id: c.id }), "Draft ready to review")) router.push("/outreach"); }} />}
    {c.allowed_stages.filter((s) => s !== "rejected").map((s) => <Button key={s} variant={s === "qualified" || c.stage !== "researching" ? "primary" : "secondary"} label={s === "qualified" ? "Qualify" : `Move to ${STAGE[s].toLowerCase()}`} clickAction={() => stage(s)} />)}
    {c.allowed_stages.includes("rejected") && <Button variant="ghost" label="Don't proceed" clickAction={() => stage("rejected")} />}</>}>
    {edit && <Verify c={c} onClose={() => setEdit(false)} onSaved={mutate} />}
    {c.first_source === "demo" && <Banner status="info" title="This author is fictional" description="Made up for the demo so that outreach can be shown without involving a real person." />}
    {c.suppressed && <Banner status="error" title="This creator asked not to be contacted" description="Outreach is blocked permanently, including after a new import." />}
    {books.length > 5 && <section className="band" aria-label="Works"><Shelf books={books} height={190} label={`Works by ${c.name}`} idle={`${books.length} works on record. Newer ones stand taller, and series are thicker.`} /></section>}
    <div className="split">
      <VStack gap={4}><TabList value={tab} onChange={setTab} hasDivider><Tab value="research" label="Research" /><Tab value="works" label={`Works (${c.works.length})`} /><Tab value="evidence" label={`Evidence (${c.sources.length})`} /><Tab value="timeline" label="Timeline" /></TabList>
        {tab === "research" && <Research c={c} />}
        {tab === "works" && <Panel><Table data={c.works} idKey="id" density="compact" columns={[{ key: "title", header: "Title", width: wide(3, 200), renderCell: (w: Work) => <Ext href={w.url}>{w.title}</Ext> }, { key: "year", header: "Year", align: "end", renderCell: (w: Work) => w.year ?? "–" }, { key: "genres", header: "Genres", renderCell: (w: Work) => w.genres.map(words).join(", ") }, { key: "series", header: "Series marker", renderCell: (w: Work) => w.series ?? "" }, { key: "source", header: "Source", renderCell: (w: Work) => SOURCE[w.source] ?? w.source }]} /></Panel>}
        {tab === "evidence" && <Panel><Table data={c.sources.map((s, i) => ({ ...s, n: i + 1 }))} idKey="id" density="compact" columns={[{ key: "n", header: "No.", align: "end" }, { key: "field", header: "Field", renderCell: (s: Source) => words(s.field) }, { key: "value", header: "Value", width: wide(3, 220) }, { key: "url", header: "Source", renderCell: (s: Source) => <Ext href={s.url}>{SOURCE[s.source] ?? s.source}</Ext> }]} /></Panel>}
        {tab === "timeline" && <Panel><ul className="rows">{c.timeline.map((t, i) => <li key={i}><HStack justify="between" gap={3}><VStack><Text weight="medium">{t.type === "stage" ? t.text.split(" to ").map((s) => STAGE[s] ?? words(s)).join(" to ") : t.type === "change" ? words(t.text) : t.text}</Text>{(t.detail || t.actor) && <Text type="supporting">{[t.detail, t.actor && `by ${t.actor}`].filter(Boolean).join(", ")}</Text>}</VStack><HStack gap={2} align="center">{t.simulated && <Simulated />}<Text type="supporting" textWrap="nowrap">{ago(t.at)}</Text></HStack></HStack></li>)}</ul></Panel>}</VStack>
      <VStack gap={4}>{score && <Panel title="Fit score" side={`Scoring ${score.model_version}`}><HStack gap={3} align="center"><span className="figure big">{score.total}</span><Priority p={score.priority} /></HStack><ul className="rows">{score.breakdown.map((f) => <li key={f.factor}><VStack gap={1}><HStack justify="between"><Text weight="medium">{f.label}</Text><Text hasTabularNumbers>{f.points} of {f.max}</Text></HStack><div style={{ background: "var(--color-accent-muted)", borderRadius: "0 4px 4px 0" }}><Bar value={f.points} max={f.max} /></div><Text type="supporting">{f.reason}</Text></VStack></li>)}</ul></Panel>}
        {c.confidence && <Panel title="How sure are we?"><ul className="rows">{Object.entries(SURE).map(([k, l]) => c.confidence![k] && <li key={k}><HStack justify="between" gap={3}><VStack><Text weight="medium">{l}</Text><Text type="supporting">{c.confidence![k].why}</Text></VStack><span className="sure" data-level={c.confidence![k].level}>{LEVEL[c.confidence![k].level]}</span></HStack></li>)}</ul></Panel>}
        <Panel title="Details"><MetadataList><MetadataListItem label="Stage"><Stage s={c.stage} /></MetadataListItem><MetadataListItem label="Checked by team">{c.verification === "verified" ? "Yes" : "Not yet"}</MetadataListItem><MetadataListItem label="Country">{c.country ? meta?.countries[c.country] ?? c.country : "Unconfirmed"}</MetadataListItem><MetadataListItem label="Writes in">{c.languages.map((l) => meta?.languages[l] ?? l).join(", ") || "Unconfirmed"}</MetadataListItem><MetadataListItem label="Genres">{c.genres.map(words).join(", ") || "Unknown"}</MetadataListItem>{c.occupations.length > 0 && <MetadataListItem label="Occupations">{c.occupations.slice(0, 5).map(words).join(", ")}</MetadataListItem>}<MetadataListItem label="Website">{c.website ? <Ext href={c.website}>{c.website.replace(/^https?:\/\/(www\.)?/, "")}</Ext> : "None on record"}</MetadataListItem>{c.wikipedia_url && <MetadataListItem label="Wikipedia"><Ext href={c.wikipedia_url}>Article</Ext></MetadataListItem>}<MetadataListItem label="Public email">{c.contact_email ?? "None on record"}{c.contact_email && c.contact_status !== "verified" && c.contact_status !== "invalid" && !c.suppressed && can("member") && <Contact id={c.id} onSaved={mutate} />}</MetadataListItem><MetadataListItem label="Campaigns">{c.campaigns.map((x) => <div key={x.id}><Link href={`/campaigns/${x.id}`}>{x.name}</Link></div>)}</MetadataListItem></MetadataList>
          {can("member") && !c.suppressed && <HStack><Button size="sm" variant="destructive" label="Record opt-out" clickAction={async () => { await act(() => api(`/creators/${c.id}/suppress`, "POST"), "Opt-out recorded. They will not be contacted"); await mutate(); }} /></HStack>}</Panel></VStack></div></Page>; }}</Load>;
}
