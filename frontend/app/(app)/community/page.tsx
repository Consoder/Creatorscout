"use client";
import { Button } from "@astryxdesign/core/Button";
import { EmptyState } from "@astryxdesign/core/EmptyState";
import { Selector } from "@astryxdesign/core/Selector";
import { HStack, VStack } from "@astryxdesign/core/Stack";
import { Tab, TabList } from "@astryxdesign/core/TabList";
import { Text } from "@astryxdesign/core/Text";
import { TextArea } from "@astryxdesign/core/TextArea";
import { TextInput } from "@astryxdesign/core/TextInput";
import { useState } from "react";
import { Empty } from "@/components/empty";
import { CreatorLink, Load, Modal, More, Page, Panel, Simulated, Stage } from "@/components/kit";
import { api, useAct, useApi, useList, useMe } from "@/lib/api";
import { ago, decided, CATEGORY, words } from "@/lib/format";
import type { Brief, CommunityMessage } from "@/lib/types";

const PLATFORMS = ["discord", "reddit", "facebook"].map((value) => ({ value, label: words(value) }));
function LinkHandle({ m, onClose, done }: { m: CommunityMessage; onClose: () => void; done: () => unknown }) {
  const act = useAct(), [q, setQ] = useState(""), found = useApi<{ items: Brief[] }>(q.length > 1 ? `/creators?q=${encodeURIComponent(q)}&limit=8` : null).data?.items ?? [];
  return <Modal open onClose={onClose} title={`Who is ${m.handle}?`} subtitle="Link this handle to a creator. Their other messages are linked too."><TextInput label="Search creators" type="search" width="100%" value={q} onChange={setQ} /><ul className="rows">{found.map((c) => <li key={c.id}><HStack justify="between" align="center"><Text>{c.name}</Text><Button size="sm" label="Link" clickAction={async () => { if (await act(() => api("/community/memberships", "POST", { creator_id: c.id, platform: m.platform, handle: m.handle }), `${m.handle} linked to ${c.name}`)) { await done(); onClose(); } }} /></HStack></li>)}</ul></Modal>;
}
function Import({ onClose, done }: { onClose: () => void; done: () => unknown }) {
  const act = useAct(), [f, setF] = useState({ platform: "reddit", handle: "", channel: "", body: "", external_id: "" });
  return <Modal open onClose={onClose} title="Add a community message" subtitle="For posts from places you are allowed to monitor."><Selector label="Platform" width="100%" value={f.platform} onChange={(v) => setF({ ...f, platform: v ?? "reddit" })} options={PLATFORMS} /><TextInput label="Author's handle" width="100%" value={f.handle} onChange={(handle) => setF({ ...f, handle })} /><TextInput label="Link or ID of the post" width="100%" description="Stops the same post being added twice." value={f.external_id} onChange={(external_id) => setF({ ...f, external_id })} /><TextArea label="Message" width="100%" rows={4} value={f.body} onChange={(body) => setF({ ...f, body })} />
    <HStack justify="end"><Button variant="primary" label="Add message" isDisabled={!f.handle || !f.body || !f.external_id} clickAction={async () => { const r = await act(() => api<{ created: number }>("/community/import", "POST", { messages: [{ ...f, channel: f.channel || null }] }), (x) => x.created ? "Message added" : "That post was already added"); if (r) { await done(); onClose(); } }} /></HStack></Modal>;
}
function Item({ m, refresh }: { m: CommunityMessage; refresh: () => unknown }) {
  const act = useAct(), { can } = useMe(), [text, setText] = useState(m.response ?? m.suggestion ?? ""), [link, setLink] = useState(false);
  return <Panel>{link && <LinkHandle m={m} onClose={() => setLink(false)} done={refresh} />}<HStack justify="between" gap={3} wrap="wrap"><HStack gap={2} align="center" wrap="wrap">{m.creator ? <><CreatorLink c={m.creator} /><Stage s={m.creator.stage} /></> : <><Text weight="semibold">{m.handle}</Text>{can("member") && <Button size="sm" variant="ghost" label="Link to a creator" onClick={() => setLink(true)} />}</>}{m.simulated && <Simulated />}</HStack><Text type="supporting">{[words(m.platform), m.channel, ago(m.posted_at)].filter(Boolean).join(", ")}</Text></HStack>
    <Text as="div"><div className="prose">{m.body}</div></Text><Text type="supporting">{CATEGORY[m.category ?? ""]}. {decided(m.classified_by)}{m.guidance.length > 0 && `. Guidance used: ${m.guidance.map((g) => g.title).join(", ")}`}</Text>
    {m.status !== "resolved" && can("member") && <><TextArea label={m.status === "answered" ? "Answer given" : "Suggested answer"} description={m.status === "open" ? "Post it in the community yourself, then record it here." : undefined} width="100%" rows={2} value={text} onChange={setText} /><HStack gap={2} justify="end"><Button label={m.status === "answered" ? "Update answer" : "Record as answered"} isDisabled={!text.trim()} clickAction={async () => { await act(() => api(`/community/messages/${m.id}/respond`, "POST", { response: text }), "Answer recorded"); await refresh(); }} /><Button variant="primary" label="Resolve" clickAction={async () => { await act(() => api(`/community/messages/${m.id}/resolve`, "POST"), "Resolved"); await refresh(); }} /></HStack></>}
    {m.status === "resolved" && m.response && <Text>Answer given: {m.response}</Text>}</Panel>;
}
export default function Community() {
  const [tab, setTab] = useState("open"), [add, setAdd] = useState(false), { can } = useMe();
  const { rows: data, more, left, error, mutate } = useList<CommunityMessage[]>(`/community/messages?status=${tab === "people" ? "open" : tab}`, 50, { keepPreviousData: false, refreshInterval: 15000 });
  const people = useApi<{ id: number; name: string; stage: string; last_message_at: string | null; messages: number }[]>("/community/engagement");
  return <Page title="Community" lead="Questions from authors in communities we are authorised to read. CreatorScout never posts on its own." actions={can("member") && <Button label="Add a message" onClick={() => setAdd(true)} />}>{add && <Import onClose={() => setAdd(false)} done={mutate} />}
    <TabList value={tab} onChange={setTab} hasDivider><Tab value="open" label="Unanswered" /><Tab value="answered" label="Answered" /><Tab value="resolved" label="Resolved" /><Tab value="people" label="Onboarded creators" /></TabList>
    {tab === "people" ? <Load data={people.data} error={people.error}>{(rows) => <Panel side="Quietest first">{rows.length ? <ul className="rows">{rows.map((p) => <li key={p.id}><HStack justify="between" align="center"><HStack gap={2} align="center"><CreatorLink c={p} /><Stage s={p.stage} /></HStack><Text color="secondary">{p.messages ? `${p.messages} messages, last ${ago(p.last_message_at!)}` : "No messages yet"}</Text></HStack></li>)}</ul> : <EmptyState title="Nobody is onboarding yet" />}</Panel>}</Load>
      : <Load data={data} error={error} retry={mutate}>{(rows) => rows.length ? <VStack gap={3}>{rows.map((m) => <Item key={`${m.id}-${m.status}`} m={m} refresh={mutate} />)}<More more={more} left={left} /></VStack> : <Panel><Empty art="settle" title={tab === "open" ? "Every question is answered" : "Nothing here yet"} /></Panel>}</Load>}</Page>;
}
