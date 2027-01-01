"use client";
import { ProgressBar } from "@astryxdesign/core/ProgressBar";
import { Text } from "@astryxdesign/core/Text";
import { ago, SOURCE } from "@/lib/format";
import type { Job } from "@/lib/types";

const NAME: Record<string, string> = { discover: "Discovery", enrich: "Research", draft: "Draft", daily: "Daily automations" };
export const running = (j?: Job | null) => j?.status === "queued" || j?.status === "running";
export function JobLine({ job }: { job: Job | null | undefined }) {
  if (!job) return <Text color="secondary">Not run yet</Text>;
  const n = NAME[job.kind] ?? job.kind;
  if (running(job)) return <ProgressBar label={job.total ? `${n}: ${job.progress} of ${job.total}` : `${n} starting`} value={job.progress} max={job.total || 1} isIndeterminate={!job.progress} />;
  if (job.status === "failed") return <Text>{n} failed {ago(job.finished_at ?? job.created_at)}. {job.error}</Text>;
  const r = job.result, bad = Object.entries(r.sources ?? {}).filter(([, s]) => s.error);
  return <Text>{n} finished {ago(job.finished_at ?? job.created_at)}{r.created != null && `: ${r.created} new, ${r.matched} already known`}{r.enriched != null && `: ${r.enriched} researched${r.failed ? `, ${r.failed} failed` : ""}`}.{bad.map(([k, s]) => ` ${SOURCE[k] ?? k} failed: ${s.error}.`)}</Text>;
}
