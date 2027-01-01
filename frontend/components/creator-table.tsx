"use client";
import { EmptyState } from "@astryxdesign/core/EmptyState";
import { VStack } from "@astryxdesign/core/Stack";
import { Table, type TableColumn, wide } from "@/components/table";
import { Text } from "@astryxdesign/core/Text";
import { useMeta } from "@/lib/api";
import { words } from "@/lib/format";
import type { Brief } from "@/lib/types";
import { Cover } from "./cover";
import { CreatorLink, Priority, ScoreStrip, Stage } from "./kit";

export function CreatorTable({ rows, extra = [], empty, stage = true }: { rows: Brief[]; stage?: boolean; extra?: TableColumn<Brief>[]; empty?: string }) {
  const meta = useMeta();
  return <div className="creators" data-stage={stage}><Table data={rows} idKey="id" hasHover density="compact" emptyState={<EmptyState title="No creators match" description={empty ?? "Change the filters, or run a campaign to find more."} />} columns={[
    { key: "name", header: "Creator", width: wide(2.2, 200), renderCell: (c: Brief) => <span className="person"><Cover c={c} small /><VStack><CreatorLink c={c} /><Text type="supporting" maxLines={1}>{c.description ?? "No description on record"}</Text></VStack></span> },
    { key: "country", header: "Country", renderCell: (c: Brief) => c.country ? meta?.countries[c.country] ?? c.country : <Text color="secondary">Unconfirmed</Text> },
    { key: "genres", header: "Genres", renderCell: (c: Brief) => c.genres.slice(0, 2).map(words).join(", ") || <Text color="secondary">Unknown</Text> },
    { key: "fit_score", header: "Fit score", align: "end", renderCell: (c: Brief) => <Text weight="semibold" hasTabularNumbers>{c.fit_score ?? "–"}</Text> },
    { key: "breakdown", header: "By factor", width: wide(1.4, 140), renderCell: (c: Brief) => <ScoreStrip rows={c.breakdown} /> },
    { key: "priority", header: "Priority", width: wide(1.6, 160), renderCell: (c: Brief) => <Priority p={c.priority} /> },
    ...(stage ? [{ key: "stage", header: "Stage", width: wide(1.5, 150), renderCell: (c: Brief) => <Stage s={c.stage} /> }] : []), ...extra]} /></div>;
}
