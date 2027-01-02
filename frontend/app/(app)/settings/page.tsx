"use client";
import { Banner } from "@astryxdesign/core/Banner";
import { Button } from "@astryxdesign/core/Button";
import { NumberInput } from "@astryxdesign/core/NumberInput";
import { Selector } from "@astryxdesign/core/Selector";
import { HStack, VStack } from "@astryxdesign/core/Stack";
import { StatusDot } from "@astryxdesign/core/StatusDot";
import { Table, wide } from "@/components/table";
import { Tab, TabList } from "@astryxdesign/core/TabList";
import { Text } from "@astryxdesign/core/Text";
import { TextInput } from "@astryxdesign/core/TextInput";
import { useSearchParams } from "next/navigation";
import { Suspense, useEffect, useState } from "react";
import { Load, Modal, More, Page, Panel } from "@/components/kit";
import { Account } from "@/components/account";
import { Evidence, Health } from "@/components/health";
import { api, useAct, useApi, useList, useMe } from "@/lib/api";
import { ago, words } from "@/lib/format";
import type { Role, User } from "@/lib/types";

const LABEL: Record<string, string> = { genre: "Genre relevance", experience: "Published writing experience", serial: "Serial storytelling potential", market: "Language and market fit", presence: "Public professional presence", completeness: "Data completeness" };
const ROLES = [{ value: "viewer", label: "Viewer" }, { value: "member", label: "Member" }, { value: "manager", label: "Manager" }, { value: "admin", label: "Admin" }];
type Config = { version: string; weights: Record<string, number>; thresholds: { high: number; medium: number }; created_at: string };

function Scoring() {
  const { data, error, mutate } = useApi<{ active: Config; history: Config[] }>("/scoring", { revalidateOnFocus: false }), act = useAct(), { can } = useMe();
  const [w, setW] = useState<Record<string, number>>({}), [t, setT] = useState({ high: 70, medium: 45 });
  useEffect(() => { if (data) { setW(data.active.weights); setT(data.active.thresholds); } }, [data]);
  const sum = Object.values(w).reduce((a, b) => a + (b || 0), 0), ro = !can("admin");
  return <Load data={data} error={error} retry={mutate}>{(d) => <div className="split"><Panel title="Score weights" side={`Active: ${d.active.version}`}>{Object.keys(LABEL).map((k) => <NumberInput key={k} label={LABEL[k]} width="100%" min={0} max={100} isIntegerOnly isReadOnly={ro} value={w[k] ?? 0} onChange={(v) => setW({ ...w, [k]: v })} />)}
    <HStack gap={3}><NumberInput label="High priority from" width="100%" min={1} max={100} isReadOnly={ro} value={t.high} onChange={(high) => setT({ ...t, high })} /><NumberInput label="Medium priority from" width="100%" min={0} max={99} isReadOnly={ro} value={t.medium} onChange={(medium) => setT({ ...t, medium })} /></HStack>
    {ro ? <Text type="supporting">Only an admin can change scoring.</Text> : <HStack justify="between" align="center"><Text weight="semibold">{sum === 100 ? "Weights add up to 100" : `Weights add up to ${sum}. They need to reach 100`}</Text><Button variant="primary" label="Save and rescore" isDisabled={sum !== 100} clickAction={async () => { await act(() => api<{ version: string; rescored: number }>("/scoring", "PUT", { weights: w, ...t }), (r) => `Saved as ${r.version}. ${r.rescored} creators rescored`); await mutate(); }} /></HStack>}</Panel>
    <VStack gap={4}><Evidence onUse={(x) => setW(x)} canUse={!ro} /><Panel title="Versions"><Text>Each score keeps the version it was made with, so past decisions can be explained.</Text><ul className="rows">{d.history.map((h) => <li key={h.version}><Text weight="semibold">{h.version}</Text> <Text color="secondary">{ago(h.created_at)}: {Object.values(h.weights).join(", ")}</Text></li>)}</ul></Panel></VStack></div>}</Load>;
}
function People() {
  const { data, error, mutate } = useApi<User[]>("/users"), act = useAct(), { me, can } = useMe(), [open, setOpen] = useState(false), blank = { name: "", email: "", password: "", role: "member" }, [f, setF] = useState(blank);
  return <Load data={data} error={error} retry={mutate}>{(rows) => <Panel title="People" side={can("admin") && <Button size="sm" label="Add person" onClick={() => setOpen(true)} />}><Modal open={open} onClose={() => setOpen(false)} title="Add person"><TextInput label="Name" width="100%" value={f.name} onChange={(name) => setF({ ...f, name })} /><TextInput label="Email" type="email" width="100%" value={f.email} onChange={(email) => setF({ ...f, email })} /><TextInput label="Password" type="password" autoComplete="new-password" width="100%" description="At least 10 characters." value={f.password} onChange={(password) => setF({ ...f, password })} /><Selector label="Role" width="100%" value={f.role} onChange={(v) => setF({ ...f, role: v ?? "member" })} options={ROLES} /><HStack justify="end"><Button variant="primary" label="Add person" clickAction={async () => { if (await act(() => api("/users", "POST", f), `${f.name} added`)) { setOpen(false); setF(blank); await mutate(); } }} /></HStack></Modal>
    <Table data={rows} idKey="id" columns={[{ key: "name", header: "Name" }, { key: "email", header: "Email", width: wide(1.6, 200) }, { key: "role", header: "Role", renderCell: (u: User) => can("admin") && u.id !== me?.id ? <Selector label={`Role for ${u.name}`} isLabelHidden size="sm" width={130} value={u.role} options={ROLES} onChange={async (v) => { await act(() => api(`/users/${u.id}`, "PATCH", { role: v as Role }), "Role changed"); await mutate(); }} /> : words(u.role) }, { key: "active", header: "Access", renderCell: (u: User) => can("admin") && u.id !== me?.id ? <Button size="sm" label={u.active ? "Turn off access" : "Restore access"} clickAction={async () => { await act(() => api(`/users/${u.id}`, "PATCH", { active: !u.active }), u.active ? "Access turned off" : "Access restored"); await mutate(); }} /> : u.active ? "On" : "Off" }]} />
    <Text type="supporting">Viewers can read but not see contact details. Members research and write. Managers approve and send. Admins also manage people and scoring.</Text></Panel>}</Load>;
}
function Integrations() {
  const { data, error } = useApi<{ name: string; ready: boolean; detail: string }[]>("/integrations"), act = useAct(), { can } = useMe();
  return <VStack gap={4}><Load data={data} error={error}>{(rows) => <Panel title="Integrations" side="Set on the server, never in the browser"><ul className="rows">{rows.map((r) => <li key={r.name}><HStack justify="between" gap={4}><HStack gap={2} align="center"><StatusDot variant={r.ready ? "success" : "neutral"} label={r.ready ? "Connected" : "Not connected"} /><Text weight="medium" textWrap="nowrap">{r.name}</Text></HStack><Text color="secondary">{r.detail}</Text></HStack></li>)}</ul></Panel>}</Load>
    {can("manager") && <Panel title="Daily automations"><Text>Queues follow-ups, flags unanswered questions, deletes old contact details and writes the daily report. It can also run every morning by itself.</Text><HStack><Button label="Run now" clickAction={async () => { await act(() => api("/automation/run", "POST"), "Automations started"); }} /></HStack></Panel>}
    {can("manager") && <Health admin={can("admin")} />}</VStack>;
}
type Log = { id: number; actor: string | null; action: string; entity: string; entity_id: number | null; detail: Record<string, unknown>; created_at: string };
function Audit() {
  const { rows: log, total, error, more, left } = useList<Log[]>("/audit", 100);
  return <Load data={log} error={error}>{(rows) => <Panel title="Audit log" side={`${total} entries`}><Table data={rows} idKey="id" density="compact" columns={[{ key: "created_at", header: "When", renderCell: (r: Log) => ago(r.created_at) }, { key: "actor", header: "Who", renderCell: (r: Log) => r.actor ?? "System" }, { key: "action", header: "What", renderCell: (r: Log) => words(r.action) }, { key: "entity", header: "Record", renderCell: (r: Log) => `${words(r.entity)} ${r.entity_id ?? ""}` }, { key: "detail", header: "Detail", width: wide(3, 240), renderCell: (r: Log) => Object.entries(r.detail).map(([k, v]) => `${words(k)}: ${typeof v === "object" ? JSON.stringify(v) : v}`).join(", ") }]} /><More more={more} left={left} /></Panel>}</Load>;
}
const TABS = ["account", "scoring", "people", "integrations", "audit"];
function Tabs() {
  const asked = useSearchParams().get("tab") ?? "", [tab, setTab] = useState(TABS.includes(asked) ? asked : "account"), { can } = useMe();
  return <Page title="Settings"><TabList value={tab} onChange={setTab} hasDivider><Tab value="account" label="My account" /><Tab value="scoring" label="Scoring" /><Tab value="people" label="People" /><Tab value="integrations" label="Integrations" /><Tab value="audit" label="Audit log" /></TabList>
    {tab === "account" ? <Account /> : tab === "scoring" ? <Scoring /> : tab === "people" ? <People /> : tab === "integrations" ? <Integrations /> : can("manager") ? <Audit /> : <Banner status="info" title="Only managers and admins can read the audit log" />}</Page>;
}
export default function SettingsPage() { return <Suspense><Tabs /></Suspense>; }
