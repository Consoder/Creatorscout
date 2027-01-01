"use client";
import { Banner } from "@astryxdesign/core/Banner";
import { Button } from "@astryxdesign/core/Button";
import { EmptyState } from "@astryxdesign/core/EmptyState";
import { HStack, VStack } from "@astryxdesign/core/Stack";
import { Table, wide } from "@/components/table";
import { Tab, TabList } from "@astryxdesign/core/TabList";
import { Text } from "@astryxdesign/core/Text";
import { useState } from "react";
import { Funnel } from "@/components/funnel";
import { Bar, Filter, Load, Page, Panel } from "@/components/kit";
import { api, useAct, useApi, useMe, useMeta } from "@/lib/api";
import { author, date, pct, SOURCE, STAGE, VARIANT, words } from "@/lib/format";
import type { Campaign, FunnelRow } from "@/lib/types";

type Group = { key: string; discovered: number; qualified: number; qualified_rate: number | null; contacted: number; replied: number; reply_rate: number | null; average_score: number | null };
type Exp = { variant: string; language: string; sent: number; replied: number; positive: number; reply_rate: number | null; enough_data: boolean };
type Workload = { id: number; name: string; role: string; open: number; overdue: number; done_7_days: number; reviews: number };
type Usage = { task: string; model: string; calls: number; input_tokens: number; output_tokens: number; cost_usd: number; latency_ms: number; failures: number };
type Data = { funnel: FunnelRow[]; bottleneck: { from: string; to: string; rate: number; waiting: number } | null; country: Group[]; genre: Group[]; source: Group[]; experiments: Exp[]; durations: { stages: { stage: string; median_days: number; moves: number }[]; onboarding_median_days: number | null; onboarded: number }; workload: Workload[]; ai_usage: Usage[]; quality: Record<string, number> };
type Report = { id: number; period: string; starts_on: string; narrative: string; generated_by: string; data: { to: string } };
const n = (key: string, header: string) => ({ key, header, align: "end" as const });

function Breakdown({ title, first, rows, name }: { title: string; first: string; rows: Group[]; name: (k: string) => string }) {
  const max = Math.max(1, ...rows.map((r) => r.qualified));
  return <Panel title={title}><Table data={rows} idKey="key" density="compact" columns={[{ key: "key", header: first, renderCell: (r: Group) => name(r.key) }, n("discovered", "Discovered"), n("qualified", "Qualified"), { key: "bar", header: "", renderCell: (r: Group) => <div style={{ minWidth: 90 }}><Bar value={r.qualified} max={max} /></div> }, { ...n("qualified_rate", "Share qualified"), renderCell: (r: Group) => pct(r.qualified_rate) }, { ...n("reply_rate", "Reply rate"), renderCell: (r: Group) => r.contacted ? `${pct(r.reply_rate)} (${r.replied} of ${r.contacted})` : "–" }, { ...n("average_score", "Average score"), renderCell: (r: Group) => r.average_score ?? "–" }]} /></Panel>;
}
function Reports() {
  const { data, error, mutate } = useApi<Report[]>("/reports"), act = useAct(), { can } = useMe();
  const make = (p: string) => async () => { await act(() => api(`/reports?period=${p}`, "POST"), "Report ready"); await mutate(); };
  return <VStack gap={3}>{can("member") && <HStack gap={2}><Button label="Report on yesterday" clickAction={make("daily")} /><Button label="Report on the last 7 days" clickAction={make("weekly")} /></HStack>}<Load data={data} error={error} retry={mutate}>{(rows) => rows.length ? <>{rows.map((r) => <Panel key={r.id} title={r.period === "daily" ? date(r.starts_on) : `${date(r.starts_on)} to ${date(r.data.to)}`} side={author(r.generated_by)}><Text as="p">{r.narrative}</Text></Panel>)}</> : <Panel><EmptyState title="No reports yet" /></Panel>}</Load></VStack>;
}
function Numbers({ d, tab }: { d: Data; tab: string }) {
  const meta = useMeta(), q = d.quality, share = (k: string) => `${q[k]} of ${q.creators}`;
  if (tab === "team") return <VStack gap={4}><Panel title="Workload"><Table data={d.workload} idKey="id" density="compact" columns={[{ key: "name", header: "Person" }, { key: "role", header: "Role", renderCell: (r: Workload) => words(r.role) }, n("open", "Open tasks"), n("overdue", "Overdue"), n("done_7_days", "Done in 7 days"), n("reviews", "Drafts reviewed")]} /></Panel>
    <Panel title="Language model use">{d.ai_usage.length ? <Table data={d.ai_usage} idKey={(r: Usage) => r.task + r.model} density="compact" columns={[{ key: "task", header: "Job", renderCell: (r: Usage) => words(r.task) }, { key: "model", header: "Model", width: wide(2, 180) }, n("calls", "Calls"), n("failures", "Failed"), { ...n("input_tokens", "Tokens in and out"), renderCell: (r: Usage) => `${r.input_tokens} / ${r.output_tokens}` }, { ...n("latency_ms", "Average time"), renderCell: (r: Usage) => `${(r.latency_ms / 1000).toFixed(1)} s` }, { ...n("cost_usd", "Cost"), renderCell: (r: Usage) => `$${r.cost_usd.toFixed(4)}` }]} /> : <Text color="secondary">No model calls yet. Everything so far came from templates and rules.</Text>}</Panel></VStack>;
  if (tab === "messages") return <Panel title="First messages by opening and language"><Banner status="info" title="Treat these as early signals" description="A comparison needs about 30 messages in each row before a difference means anything. Simulated replies are included." /><Table data={d.experiments} idKey={(r: Exp) => r.variant + r.language} density="compact" emptyState={<EmptyState title="No messages sent yet" />} columns={[{ key: "variant", header: "Opening", width: wide(1.6, 160), renderCell: (r: Exp) => VARIANT[r.variant] ?? r.variant }, { key: "language", header: "Language", renderCell: (r: Exp) => meta?.languages[r.language] ?? r.language }, n("sent", "Sent"), n("replied", "Replied"), n("positive", "Positive"), { ...n("reply_rate", "Reply rate"), renderCell: (r: Exp) => pct(r.reply_rate) }, { key: "enough_data", header: "Enough data", renderCell: (r: Exp) => r.enough_data ? "Yes" : "Not yet" }]} /></Panel>;
  return <VStack gap={4}>{d.bottleneck && <Banner status="warning" title={`Most creators stop between ${STAGE[d.bottleneck.from].toLowerCase()} and ${STAGE[d.bottleneck.to].toLowerCase()}`} description={`${pct(d.bottleneck.rate)} of ${d.bottleneck.waiting} creators continued.`} />}
    <div className="split"><Panel title="Acquisition funnel"><Funnel rows={d.funnel} /></Panel><VStack gap={4}><Panel title="Time in each stage"><Table data={d.durations.stages} idKey="stage" density="compact" emptyState={<Text color="secondary">No stage changes yet.</Text>} columns={[{ key: "stage", header: "Stage", renderCell: (r: { stage: string }) => STAGE[r.stage] }, n("median_days", "Median days"), n("moves", "Moves")]} /><Text>{d.durations.onboarding_median_days == null ? "Nobody has finished onboarding yet." : `Discovery to onboarded takes a median of ${d.durations.onboarding_median_days} days, from ${d.durations.onboarded} creators.`}</Text></Panel>
      <Panel title="Data quality"><ul className="rows">{[["Country known", share("with_country")], ["Language known", share("with_language")], ["Genre known", share("with_genre")], ["Works on record", share("with_works")], ["Facts with evidence", `${q.facts_with_evidence} of ${q.facts}`], ["Labelled as inference", q.inferences]].map(([a, b]) => <li key={a}><HStack justify="between"><Text>{a}</Text><Text weight="semibold" hasTabularNumbers>{b}</Text></HStack></li>)}</ul></Panel></VStack></div>
    <Breakdown title="By country" first="Country" rows={d.country} name={(k) => meta?.countries[k] ?? "Unconfirmed"} /><Breakdown title="By genre" first="Genre" rows={d.genre} name={words} /><Breakdown title="By discovery source" first="Source" rows={d.source} name={(k) => SOURCE[k] ?? k} /></VStack>;
}
export default function Analytics() {
  const [camp, setCamp] = useState(""), [tab, setTab] = useState("acquisition"), camps = useApi<Campaign[]>("/campaigns").data ?? [];
  const { data, error, mutate } = useApi<Data>(`/analytics/details${camp ? `?campaign=${camp}` : ""}`);
  return <Page title="Analytics" lead="Counted from stored events each time you open this page. Creators with two genres count in both." actions={tab === "acquisition" && <Filter label="Campaign" width={270} all="All campaigns" value={camp} onChange={setCamp} options={camps.map((c) => ({ value: String(c.id), label: c.name }))} />}>
    <TabList value={tab} onChange={setTab} hasDivider><Tab value="acquisition" label="Acquisition" /><Tab value="messages" label="Messages" /><Tab value="team" label="Team and AI" /><Tab value="reports" label="Reports" /></TabList>{tab === "reports" ? <Reports /> : <Load data={data} error={error} retry={mutate}>{(d) => <Numbers d={d} tab={tab} />}</Load>}</Page>;
}
