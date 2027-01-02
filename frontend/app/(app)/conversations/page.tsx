"use client";
import { Button } from "@astryxdesign/core/Button";
import { CheckboxInput } from "@astryxdesign/core/CheckboxInput";
import { Link } from "@astryxdesign/core/Link";
import { Selector } from "@astryxdesign/core/Selector";
import { HStack, VStack } from "@astryxdesign/core/Stack";
import { Text } from "@astryxdesign/core/Text";
import { TextArea } from "@astryxdesign/core/TextArea";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useEffect, useRef, useState } from "react";
import { Empty } from "@/components/empty";
import { Load, More, Page, Panel, Simulated, Stage, Translate } from "@/components/kit";
import { api, useAct, useApi, useList, useMe } from "@/lib/api";
import { ago, decided, CATEGORY, REPLY_CATEGORIES } from "@/lib/format";
import type { Brief, Draft, Message } from "@/lib/types";

function Words({ m, ask }: { m: Message; ask?: () => Promise<unknown> }) {
  const [own, setOwn] = useState(false), en = !!m.english && !own, subject = (en && m.english_subject) || m.subject;
  return <div lang={en ? "en" : undefined}>{subject && <Text weight="medium">{subject}</Text>}<Text as="div"><div className="prose">{en ? m.english : m.body}</div></Text>{m.english !== m.body && <Translate english={!!m.english} own={own} onSwap={() => setOwn(!own)} onAsk={ask} />}</div>;
}
function Thread({ id, refresh }: { id: number; refresh: () => unknown }) {
  const { data, error, mutate } = useApi<{ creator: Brief; messages: Message[] }>(`/conversations/${id}`, { keepPreviousData: false }), act = useAct(), { can } = useMe(), router = useRouter();
  const [body, setBody] = useState(""), [sim, setSim] = useState(true);
  // Open on the newest message, not the oldest.
  const thread = useRef<HTMLDivElement>(null), count = data?.messages.length;
  useEffect(() => { if (thread.current) thread.current.scrollTop = thread.current.scrollHeight; }, [count]);
  const all = () => Promise.all([mutate(), refresh()]);
  return <Load data={data} error={error} retry={mutate}>{({ creator: c, messages }) => <VStack gap={4}><Panel title={c.name} side={<HStack gap={2} align="center"><Stage s={c.stage} /><Link href={`/creators/${c.id}`}>Open profile</Link></HStack>}><div className="thread" ref={thread} tabIndex={0} role="group" aria-label="Messages"><VStack gap={3}>{messages.map((m) => <div key={m.id} className={`msg ${m.direction}`}><VStack gap={1.5}>
    <HStack gap={2} align="center" wrap="wrap"><Text weight="semibold">{m.direction === "out" ? "Our message" : c.name}</Text><Text type="supporting">{ago(m.created_at)}</Text>{m.simulated && <Simulated />}</HStack><Words m={m} ask={can("member") && m.direction === "in" ? async () => { await act(() => api(`/conversations/messages/${m.id}/translate`, "POST")); await all(); } : undefined} />
    {m.direction === "in" && <HStack gap={2} align="center" wrap="wrap">{can("member") ? <Selector label="Reply category" isLabelHidden size="sm" width={180} value={m.category ?? undefined} onChange={async (v) => { if (v && v !== m.category) { await act(() => api(`/conversations/messages/${m.id}/category`, "POST", { category: v }), `Marked as ${CATEGORY[v].toLowerCase()}`); await all(); } }} options={REPLY_CATEGORIES.map((k) => ({ value: k, label: CATEGORY[k] }))} /> : <Text weight="medium">{CATEGORY[m.category ?? ""]}</Text>}<Text type="supporting">{decided(m.classified_by)}. {m.rationale}</Text></HStack>}</VStack></div>)}</VStack></div>
    {can("member") && !c.suppressed && ["replied", "interested", "meeting", "onboarding"].includes(c.stage) && <HStack><Button label="Draft a reply" clickAction={async () => { if (await act(() => api<Draft>("/drafts", "POST", { creator_id: c.id, kind: "reply" }), "Reply drafted. Review it in Outreach")) router.push("/outreach"); }} /></HStack>}</Panel>
    {can("member") && !c.suppressed && <Panel title="Record a reply"><TextArea label="What they wrote" width="100%" rows={2} value={body} onChange={setBody} /><CheckboxInput label="This is a simulated reply for the demo" value={sim} onChange={setSim} /><HStack justify="end"><Button variant="primary" label="Record reply" isDisabled={!body.trim()} clickAction={async () => { const r = await act(() => api<Message>("/conversations/reply", "POST", { creator_id: c.id, body, simulated: sim }), (m) => `Recorded as ${CATEGORY[m.category ?? "unclear"].toLowerCase()}`); if (r) { setBody(""); await all(); } }} /></HStack></Panel>}</VStack>}</Load>;
}
function View() {
  const params = useSearchParams(), { rows: data, total, more, left, error, mutate } = useList<{ creator: Brief; last: Message }[]>("/conversations", 100), [picked, setPicked] = useState(Number(params.get("creator")) || 0);
  return <Page title="Conversations" lead="An interested reply is only interest. Nothing here counts as agreement to terms."><Load data={data} error={error} retry={mutate}>{(rows) => { const id = picked || rows[0]?.creator.id; return id ? <div className="list-detail"><Panel side={`${total} threads`}><div className="picks">{rows.map(({ creator: c, last }) => <button key={c.id} className="pick" aria-current={c.id === id} onClick={() => setPicked(c.id)}><HStack justify="between" gap={2}><Text weight="semibold">{c.name}</Text><Text type="supporting" textWrap="nowrap">{ago(last.created_at)}</Text></HStack><Text type="supporting" display="block" maxLines={1}>{last.direction === "in" ? CATEGORY[last.category ?? ""] : "Waiting for a reply"}</Text></button>)}<More more={more} left={left} /></div></Panel><Thread key={id} id={id} refresh={mutate} /></div> : <Panel><Empty art="plug" title="No conversations yet" description="Threads appear once an approved message is sent." /></Panel>; }}</Load></Page>;
}
export default function Conversations() { return <Suspense><View /></Suspense>; }
