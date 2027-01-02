"use client";
import { Button } from "@astryxdesign/core/Button";
import { HStack, VStack } from "@astryxdesign/core/Stack";
import { Text } from "@astryxdesign/core/Text";
import { api, useAct, useApi } from "@/lib/api";
import { ago, words } from "@/lib/format";
import type { Job } from "@/lib/types";
import { Load, Panel } from "./kit";

type Rate = { n: number; yes: number; rate: number | null; low: number | null; high: number | null };
type Result = { outcomes: (Rate & { key: string; enough: boolean; orders_right: number | null; bands: (Rate & { band: string })[] })[]; real_letters: number; needed: { to_read: number; to_learn: number }; suggestion: { weights: Record<string, number>; before: number; after: number; writers: number } | null };
const ASKED: Record<string, string> = { qualified: "We said yes", approved: "Letter approved", replied: "Wrote back", positive: "Liked the idea", meeting: "Met us", onboarded: "Joined" };

/** Does a high score really mean a better chance? Practice letters never count. */
export function Evidence({ onUse, canUse }: { onUse: (w: Record<string, number>) => void; canUse: boolean }) {
  const { data, error } = useApi<Result>("/analytics/evaluation");
  return <Load data={data} error={error}>{(d) => <Panel title="Does the score work?"><Text>Real answers only. Practice letters do not count.</Text>
    <ul className="rows">{d.outcomes.map((o) => <li key={o.key}><HStack justify="between" gap={3}><Text weight="medium">{ASKED[o.key] ?? words(o.key)}</Text><Text color="secondary">{o.enough ? `A higher score was right ${o.orders_right} times in 100` : `${o.n} so far. Needs ${d.needed.to_read} to say anything`}</Text></HStack></li>)}</ul>
    {d.suggestion ? <HStack justify="between" align="center" gap={3}><Text>Learned from {d.suggestion.writers} writers, these weights would do better.</Text>{canUse && <Button size="sm" label="Try them" onClick={() => onUse(d.suggestion!.weights)} />}</HStack> : <Text type="supporting">New weights are suggested after {d.needed.to_learn} real letters. There are {d.real_letters} now.</Text>}</Panel>}</Load>;
}

type Speed = { requests: number; failed: number; p50_ms: number | null; p95_ms: number | null; p99_ms: number | null };
/** What is stuck, and how fast the answers are. */
export function Health({ admin }: { admin: boolean }) {
  const status = useApi<{ jobs: Record<string, number>; letters: Record<string, number> }>("/status", { refreshInterval: 30000 }), speed = useApi<Speed>(admin ? "/speed" : null).data, failed = useApi<Job[]>("/jobs?status=failed"), act = useAct();
  const time = (ms: number | null) => ms == null ? "No visits yet" : ms < 1000 ? `${Math.round(ms)} ms` : `${(ms / 1000).toFixed(1)} s`;
  const line = (a: string, b: string | number) => <li key={a}><HStack justify="between"><Text>{a}</Text><Text weight="semibold" hasTabularNumbers>{b}</Text></HStack></li>;
  return <Load data={status.data} error={status.error}>{(s) => <div className="split"><Panel title="Is anything stuck?"><ul className="rows">{line("Jobs waiting", (s.jobs.queued ?? 0) + (s.jobs.retrying ?? 0))}{line("Jobs running", s.jobs.running ?? 0)}{line("Jobs that failed", s.jobs.failed ?? 0)}{line("Letters waiting to go", s.letters.waiting ?? 0)}{line("Letters to check", s.letters.unsure ?? 0)}</ul>
      {!!failed.data?.length && <ul className="rows">{failed.data.slice(0, 5).map((j) => <li key={j.id}><HStack justify="between" align="center" gap={3}><VStack><Text weight="medium">{words(j.kind)}, {ago(j.created_at)}</Text><Text type="supporting">{j.error}</Text></VStack><Button size="sm" label="Try again" clickAction={async () => { await act(() => api(`/jobs/${j.id}/retry`, "POST"), "Started again"); await Promise.all([failed.mutate(), status.mutate()]); }} /></HStack></li>)}</ul>}</Panel>
    {speed && <Panel title="How fast is it?" side="Last 24 hours"><ul className="rows">{line("Half of all answers within", time(speed.p50_ms))}{line("95 of 100 within", time(speed.p95_ms))}{line("99 of 100 within", time(speed.p99_ms))}{line("Requests", speed.requests)}{line("That broke", speed.failed)}</ul></Panel>}</div>}</Load>;
}
