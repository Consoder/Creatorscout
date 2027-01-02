"use client";
import { Banner } from "@astryxdesign/core/Banner";
import { Button } from "@astryxdesign/core/Button";
import { Card } from "@astryxdesign/core/Card";
import { Dialog, DialogHeader } from "@astryxdesign/core/Dialog";
import { Heading } from "@astryxdesign/core/Heading";
import { Link } from "@astryxdesign/core/Link";
import { Selector } from "@astryxdesign/core/Selector";
import { Skeleton } from "@astryxdesign/core/Skeleton";
import { HStack, VStack } from "@astryxdesign/core/Stack";
import { Text } from "@astryxdesign/core/Text";
import { Languages } from "lucide-react";
import { useState } from "react";
import { PRIORITY, safeUrl, STAGE } from "@/lib/format";
import { About } from "./about";
import type { Brief, Factor } from "@/lib/types";

export function Page({ title, lead, actions, children }: { title: string; lead?: React.ReactNode; actions?: React.ReactNode; children: React.ReactNode }) {
  return <VStack gap={5}><HStack gap={4} justify="between" align="start" wrap="wrap"><VStack gap={1} maxWidth="96ch"><HStack gap={2} align="center"><Heading level={1}>{title}</Heading><About title={title} /></HStack>{lead && <Text color="secondary" as="div">{lead}</Text>}</VStack>{actions && <HStack gap={2} align="end" wrap="wrap">{actions}</HStack>}</HStack>{children}</VStack>;
}
export function Panel({ title, side, children }: { title?: string; side?: React.ReactNode; children: React.ReactNode }) {
  return <Card><VStack gap={3}>{(title || side) && <HStack justify="between" align="center" gap={3} wrap="wrap">{title ? <Heading level={2}>{title}</Heading> : <span />}{side && <Text type="supporting" as="div">{side}</Text>}</HStack>}{children}</VStack></Card>;
}
/** One place for what every screen shows before its data is ready. */
export function Load<T>({ data, error, retry, children }: { data: T | undefined; error?: Error; retry?: () => unknown; children: (d: T) => React.ReactNode }) {
  if (data !== undefined) return <>{children(data)}</>;
  if (error) return <Banner status="error" title="This page could not load" description={error.message} endContent={retry && <Button label="Try again" size="sm" onClick={() => retry()} />} />;
  return <VStack gap={3}><div role="status" aria-label="Loading">{[72, 240, 160].map((h, i) => <div key={h} style={{ marginBottom: 12 }}><Skeleton height={h} index={i} /></div>)}</div></VStack>;
}
export const More = ({ more, left }: { more?: () => void; left: number }) => more ? <HStack justify="center"><Button label={`Show more (${left} left)`} onClick={more} /></HStack> : left > 0 ? <Text type="supporting">{left} more are not shown. Use the filters to find them.</Text> : null;
export const Simulated = () => <span className="sim" title="Demo activity. This did not really happen."><span>Simulated</span></span>;
export const Fictional = () => <span className="sim" title="Made up for the demo. Not a real person."><span>Fictional</span></span>;
/** The one translate button, the same on every letter and message. English shows first; this brings back the writer's own words. */
export function Translate({ english, own, onSwap, onAsk }: { english: boolean; own: boolean; onSwap: () => void; onAsk?: () => Promise<unknown> }) {
  const [busy, setBusy] = useState(false);
  if (!english && !onAsk) return null;
  return <button type="button" className="swap" disabled={busy} onClick={async () => { if (english) return onSwap(); setBusy(true); await onAsk!(); setBusy(false); }}><Languages size={17} aria-hidden="true" />{busy ? "Translating" : !english || own ? "Translate to English" : "Show original"}</button>;
}
const dot = { high: "success", medium: "accent", low: "neutral", needs_verification: "warning" } as const;
export const Priority = ({ p }: { p: string | null }) => p ? <HStack gap={1.5} align="center"><i className={`dot ${dot[p as keyof typeof dot] ?? "neutral"}`} /><Text textWrap="nowrap">{PRIORITY[p] ?? p}</Text></HStack> : <Text color="secondary">Not scored</Text>;
const PATH = ["discovered", "researching", "qualified", "approved", "contacted", "replied", "interested", "meeting", "onboarding", "onboarded", "active"];
/** The stage name over a ruler of every stage, filled up to this one. */
export const Stage = ({ s }: { s: string }) => <span className={s === "rejected" ? "stage out" : "stage"}>{STAGE[s] ?? s}<i aria-hidden="true">{PATH.map((p, i) => <b key={p} className={i <= PATH.indexOf(s) ? "on" : ""} />)}</i></span>;

/** One cell per scoring factor, always in the same order. Width is the factor's weight, fill is the points earned. */
export function ScoreStrip({ rows }: { rows: Factor[] | null | undefined }) {
  if (!rows?.length) return null;
  const parts = rows.map((r) => `${r.label}: ${r.points} of ${r.max}`);
  return <div className="strip" role="img" aria-label={parts.join(", ")} title={parts.join("\n")}>{rows.filter((r) => r.max > 0).map((r) => <span key={r.factor} style={{ flexGrow: r.max }}><i style={{ width: `${(100 * r.points) / r.max}%` }} /></span>)}</div>;
}
export const Bar = ({ value, max }: { value: number; max: number }) => <div className="bar" style={{ width: `${max ? Math.max(value ? 1 : 0, (100 * value) / max) : 0}%` }} />;
export function Ext({ href, children }: { href: string | null | undefined; children: React.ReactNode }) {
  const u = safeUrl(href);
  return u ? <Link href={u} isExternalLink>{children}</Link> : <Text>{children}</Text>;
}
export const CreatorLink = ({ c }: { c: Pick<Brief, "id" | "name"> & { first_source?: string } }) => <span><Link href={`/creators/${c.id}`} weight="semibold" color="primary">{c.name}</Link>{c.first_source === "demo" && <> <Fictional /></>}</span>;
export function Filter({ label, value, onChange, options, all, width = 190 }: { label: string; value: string; onChange: (v: string) => void; options: { value: string; label: string }[]; all: string; width?: number }) {
  return <Selector label={label} isLabelHidden width={width} placeholder={all} hasClear value={value || null} onChange={(v) => onChange(v ?? "")} options={options} />;
}
export function Modal({ title, subtitle, open, onClose, width = 480, children }: { title: string; subtitle?: string; open: boolean; onClose: () => void; width?: number; children: React.ReactNode }) {
  return <Dialog isOpen={open} onOpenChange={(o) => { if (!o) onClose(); }} width={width} maxHeight="90dvh" purpose="form" padding={5}><VStack gap={4}><DialogHeader title={title} subtitle={subtitle} onOpenChange={() => onClose()} />{children}</VStack></Dialog>;
}
