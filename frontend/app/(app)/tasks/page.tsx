"use client";
import { Button } from "@astryxdesign/core/Button";
import { EmptyState } from "@astryxdesign/core/EmptyState";
import { Link } from "@astryxdesign/core/Link";
import { NumberInput } from "@astryxdesign/core/NumberInput";
import { Selector } from "@astryxdesign/core/Selector";
import { HStack, VStack } from "@astryxdesign/core/Stack";
import { Table, wide } from "@/components/table";
import { Tab, TabList } from "@astryxdesign/core/TabList";
import { Text } from "@astryxdesign/core/Text";
import { TextInput } from "@astryxdesign/core/TextInput";
import { useState } from "react";
import { More, Filter, Load, Modal, Page, Panel } from "@/components/kit";
import { api, useAct, useApi, useList, useMe } from "@/lib/api";
import { date, TASK } from "@/lib/format";
import type { Task, User } from "@/lib/types";

const GO: Record<string, string> = { followup: "/outreach", community: "/community", duplicate: "/research" };
export default function Tasks() {
  const [tab, setTab] = useState("mine"), [kind, setKind] = useState(""), [open, setOpen] = useState(false), [f, setF] = useState({ title: "", due_days: 3, assignee_id: "" });
  const act = useAct(), { can } = useMe(), users = (useApi<User[]>("/users").data ?? []).filter((u) => u.active && u.role !== "viewer");
  const { rows: data, error, mutate, more, left } = useList<{ counts: Record<string, number>; items: Task[] }>(`/tasks?status=${tab === "done" ? "done" : "open"}&mine=${tab === "mine"}${kind ? `&kind=${kind}` : ""}`, 100);
  /** The row goes at once. If the server says no, it comes back. */
  const flip = (t: Task) => act(() => mutate(async (old) => { await api(`/tasks/${t.id}`, "PATCH", { status: t.status === "open" ? "done" : "open" }); return old && { ...old, rows: { ...old.rows, items: old.rows.items.filter((x) => x.id !== t.id) } }; }, { optimisticData: (old) => ({ total: (old?.total ?? 1) - 1, rows: { counts: old?.rows.counts ?? {}, items: old?.rows.items.filter((x) => x.id !== t.id) ?? [] } }), rollbackOnError: true, revalidate: true }), t.status === "open" ? "Task done" : "Task reopened");
  const people = users.map((u) => ({ value: String(u.id), label: u.name }));
  return <Page title="Tasks" lead="Most of these are created automatically and close themselves when the work is done." actions={can("member") && <Button variant="primary" label="New task" onClick={() => setOpen(true)} />}>
    <Modal open={open} onClose={() => setOpen(false)} title="New task"><TextInput label="What needs doing" width="100%" value={f.title} onChange={(title) => setF({ ...f, title })} /><Selector label="Assign to" width="100%" placeholder="Me" value={f.assignee_id || undefined} onChange={(v) => setF({ ...f, assignee_id: v ?? "" })} options={people} /><NumberInput label="Due in" units="days" width="100%" min={0} max={365} isIntegerOnly value={f.due_days} onChange={(due_days) => setF({ ...f, due_days })} /><HStack justify="end"><Button variant="primary" label="Create task" isDisabled={!f.title.trim()} clickAction={async () => { if (await act(() => api("/tasks", "POST", { title: f.title, due_days: f.due_days, assignee_id: f.assignee_id ? Number(f.assignee_id) : null }), "Task created")) { setOpen(false); setF({ title: "", due_days: 3, assignee_id: "" }); await mutate(); } }} /></HStack></Modal>
    <HStack justify="between" align="end" wrap="wrap" gap={3}><TabList value={tab} onChange={setTab}><Tab value="mine" label="Mine" /><Tab value="all" label="Everyone's" /><Tab value="done" label="Done" /></TabList><Filter label="Type" all="All types" value={kind} onChange={setKind} options={Object.entries(TASK).map(([value, l]) => ({ value, label: data?.counts[value] ? `${l} (${data.counts[value]})` : l }))} /></HStack>
    <Load data={data} error={error} retry={mutate}>{(d) => <Panel><Table data={d.items} idKey="id" hasHover density="compact" emptyState={<EmptyState title="No tasks here" description={tab === "mine" ? "Nothing is assigned to you right now." : undefined} />} columns={[
      { key: "title", header: "Task", width: wide(3, 220), renderCell: (t: Task) => { const to = GO[t.kind] ?? (t.creator_id ? `/creators/${t.creator_id}` : null); return to ? <Link href={to}>{t.title}</Link> : t.title; } },
      { key: "kind", header: "Type", renderCell: (t: Task) => TASK[t.kind] ?? t.kind }, { key: "due_at", header: "Due", renderCell: (t: Task) => t.due_at ? <Text weight={t.overdue ? "semibold" : "normal"}>{t.overdue ? "Overdue, " : ""}{date(t.due_at)}</Text> : "" },
      { key: "assignee", header: "Assigned to", width: wide(1.3, 170), renderCell: (t: Task) => can("member") && t.status === "open" ? <Selector label={`Assign ${t.title}`} isLabelHidden size="sm" variant="ghost" width={150} placeholder="Nobody" value={t.assignee_id ? String(t.assignee_id) : undefined} options={people} onChange={async (v) => { await act(() => api(`/tasks/${t.id}`, "PATCH", { assignee_id: Number(v) }), "Task reassigned"); await mutate(); }} /> : t.assignee ?? "Nobody" },
      { key: "act", header: "", width: wide(1, 120), align: "end", renderCell: (t: Task) => can("member") ? <Button size="sm" label={t.status === "open" ? "Mark done" : "Reopen"} onClick={() => void flip(t)} /> : null }]} /><More more={more} left={left} /></Panel>}</Load></Page>;
}
