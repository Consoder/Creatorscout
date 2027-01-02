"use client";
import { Banner } from "@astryxdesign/core/Banner";
import { Button } from "@astryxdesign/core/Button";
import { Link } from "@astryxdesign/core/Link";
import { Selector } from "@astryxdesign/core/Selector";
import { HStack, VStack } from "@astryxdesign/core/Stack";
import { Tab, TabList } from "@astryxdesign/core/TabList";
import { Text } from "@astryxdesign/core/Text";
import { TextArea } from "@astryxdesign/core/TextArea";
import { TextInput } from "@astryxdesign/core/TextInput";
import { useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";
import { Empty } from "@/components/empty";
import { Ext, Load, More, Page, Panel } from "@/components/kit";
import { api, useAct, useApi, useList, useMe, useMeta } from "@/lib/api";
import { ago, author, VARIANT, words } from "@/lib/format";
import type { Draft } from "@/lib/types";

const TABS = [["pending", "To review"], ["approved", "Approved"], ["sent", "Sent"], ["rejected", "Rejected"], ["failed", "Failed"], ["sending", "On the way"], ["unsure", "To check"]];
const KIND: Record<string, string> = { initial: "First message", followup: "Follow-up", reply: "Reply" };
type Status = { mode: string; daily_limit: number; sent_today: number };

function Editor({ d, real, refresh, select }: { d: Draft; real: boolean; refresh: () => unknown; select: (id: number) => void }) {
  const act = useAct(), { can } = useMe(), meta = useMeta(), [subject, setSubject] = useState(d.subject), [body, setBody] = useState(d.body), [lang, setLang] = useState(d.language);
  const dirty = subject !== d.subject || body !== d.body, editable = can("member") && ["pending", "approved"].includes(d.status);
  const run = async (p: string, done: string, b?: unknown) => { await act(() => api(`/drafts/${d.id}/${p}`, "POST", b), done); await refresh(); };
  return <VStack gap={4}><Panel title={`${KIND[d.kind]} to ${d.creator.name}`} side={author(d.generated_by)}>
    <Text type="supporting">{meta?.languages[d.language]}, {VARIANT[d.variant]?.toLowerCase()}, written {ago(d.created_at)}. <Link href={`/creators/${d.creator_id}`}>Open profile</Link></Text>
    <HStack gap={2} wrap="wrap" justify="between"><HStack gap={2} align="end">{d.status === "pending" && can("member") && <><Selector label="Rewrite language" isLabelHidden width={130} value={lang} onChange={(v) => setLang(v ?? "en")} options={["en", "fr", "de", "es"].map((l) => ({ value: l, label: meta?.languages[l] ?? l }))} /><Button label="Write another" clickAction={async () => { const n = await act(() => api<Draft>("/drafts", "POST", { creator_id: d.creator_id, kind: d.kind, language: lang, variant: d.variant }), "New draft ready"); await refresh(); if (n) select(n.id); }} /></>}</HStack>
      <HStack gap={2}>{dirty && editable && <Button label="Save changes" clickAction={async () => { await act(() => api(`/drafts/${d.id}`, "PUT", { subject, body }), "Changes saved"); await refresh(); }} />}
        {can("manager") && ["pending", "approved", "failed"].includes(d.status) && <Button variant="ghost" label="Reject" clickAction={() => run("reject", "Draft rejected", {})} />}
        {can("manager") && d.status === "pending" && <Button variant="primary" label="Approve" isDisabled={dirty} clickAction={() => run("approve", "Draft approved")} />}
        {can("manager") && d.status === "approved" && <Button variant="primary" isDisabled={dirty || (real && d.creator.contact_status !== "verified")} label={real ? "Send email" : "Simulate sending"} clickAction={() => run("send", real ? "Email sent" : "Recorded as a simulated send. Nobody was contacted")} />}</HStack></HStack>
    {real && d.status === "approved" && d.creator.contact_status !== "verified" && <Banner status="info" title="Check the address first" description="Open the profile and confirm this writer's email. Then the letter can go." />}
    {d.status === "unsure" && <Banner status="warning" title="Did this letter arrive?" description="The mail service did not answer. Look in its list of sent mail, then tell us." endContent={can("manager") && <HStack gap={2}><Button size="sm" label="Yes, it went out" clickAction={() => run("settle", "Marked as sent", { arrived: true })} /><Button size="sm" label="No" clickAction={() => run("settle", "Back to approved. You can send it again", { arrived: false })} /></HStack>} />}
    {d.status === "sending" && d.delivery && <Banner status="info" title={d.delivery.attempts > 1 ? "Trying again" : "On its way"} description={d.delivery.next_try_at ? "The mail service was busy. It is sent again by itself." : undefined} />}
    {d.status === "failed" && d.delivery?.error && <Banner status="error" title="This letter was not sent" description={d.delivery.error} />}
    {d.warnings.map((w) => <Banner key={w} status="warning" title={w} />)}
    <TextInput label="Subject" width="100%" value={subject} onChange={setSubject} isReadOnly={!editable} /><TextArea label="Message" width="100%" rows={13} value={body} onChange={setBody} isReadOnly={!editable} />
    {dirty && d.status === "approved" && <Text type="supporting">Saving an edit sends this draft back for approval.</Text>}
  </Panel>
    {d.language !== "en" && (d.translation_stale || !d.english_body) && can("member") && <HStack><Button label="Translate to English" isDisabled={dirty} clickAction={async () => { await act(() => api(`/drafts/${d.id}/translate`, "POST"), "Translated"); await refresh(); }} /></HStack>}
    {d.language !== "en" && d.english_body && <Panel title="In English" side={d.translation_stale ? "From before the last edit" : undefined}><Text weight="semibold">{d.english_subject}</Text><Text as="div"><div className="prose">{d.english_body}</div></Text></Panel>}
    {d.evidence.length > 0 && <Panel title="Facts used"><ul className="rows">{d.evidence.map((e, i) => <li key={i}><Text>{words(e.field)}: <Ext href={e.url}>{e.value}</Ext></Text></li>)}</ul></Panel>}</VStack>;
}
function Studio() {
  const asked = Number(useSearchParams().get("draft")) || undefined, [tab, setTab] = useState("pending"), [picked, setPicked] = useState<number | undefined>(asked);
  const { rows: data, total, more, left, error, mutate } = useList<Draft[]>(`/drafts?status=${tab}`, 100, { keepPreviousData: false, refreshInterval: 15000 }), { data: status, error: unknown } = useApi<Status>("/outreach/status"), real = !!status && status.mode !== "simulated";
  return <Page title="Outreach" lead="Every message is read and approved by a manager before it can go out.">
    {status?.mode === "simulated" && <Banner status="info" title="Sending is simulated" description="Approved messages are recorded as demo activity. No email leaves this system." />}
    {real && <Text color="secondary">{status.sent_today} of {status.daily_limit} emails sent today.</Text>}
    {/* The note above comes first, so nothing below it is pushed down when it arrives. */}
    {!status && !unknown ? <Load data={undefined}>{() => null}</Load> : <><TabList value={tab} onChange={(t) => { setTab(t); setPicked(undefined); }} hasDivider>{TABS.map(([v, l]) => <Tab key={v} value={v} label={l} />)}</TabList>
    <Load data={data} error={error} retry={mutate}>{(rows) => { const d = rows.find((x) => x.id === picked) ?? rows[0]; return d ? <div className="list-detail"><Panel side={`${total} drafts`}><div className="picks">{rows.map((r) => <button key={r.id} className="pick" aria-current={r.id === d.id} onClick={() => setPicked(r.id)}><Text weight="semibold" display="block">{r.creator.name}</Text><Text type="supporting" display="block" maxLines={1}>{r.subject}</Text></button>)}<More more={more} left={left} /></div></Panel><Editor key={`${d.id}-${d.body.length}-${d.status}`} d={d} real={real} refresh={mutate} select={setPicked} /></div>
      : <Panel><Empty art="drawer" title={tab === "pending" ? "Nothing to review" : "No drafts here"} description="Qualify a creator in the research queue and a draft is written for them." actions={<Button label="Open the research queue" href="/research" />} /></Panel>; }}</Load></>}</Page>;
}
export default function Outreach() { return <Suspense><Studio /></Suspense>; }
