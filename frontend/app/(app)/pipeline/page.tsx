"use client";
import { Card } from "@astryxdesign/core/Card";
import { Heading } from "@astryxdesign/core/Heading";
import { Selector } from "@astryxdesign/core/Selector";
import { HStack, VStack } from "@astryxdesign/core/Stack";
import { Text } from "@astryxdesign/core/Text";
import { useState } from "react";
import { CreatorLink, Filter, Load, Page } from "@/components/kit";
import { api, useAct, useApi, useMe, useMeta } from "@/lib/api";
import { STAGE, words } from "@/lib/format";
import type { Brief, Campaign } from "@/lib/types";

export default function Pipeline() {
  const [camp, setCamp] = useState(""), camps = useApi<Campaign[]>("/campaigns").data ?? [], act = useAct(), { can } = useMe(), meta = useMeta();
  const { data, error, mutate } = useApi<{ stage: string; count: number; items: Brief[] }[]>(`/pipeline${camp ? `?campaign=${camp}` : ""}`);
  return <Page title="Pipeline" lead="Approved, contacted and replied are set by recorded events, so a card can't be moved there by hand." actions={<Filter label="Campaign" width={270} all="All campaigns" value={camp} onChange={setCamp} options={camps.map((c) => ({ value: String(c.id), label: c.name }))} />}>
    <Load data={data} error={error} retry={mutate}>{(cols) => <div className="board" tabIndex={0} role="group" aria-label="Pipeline stages">{cols.map((col) => <section key={col.stage} className={col.count ? undefined : "bare"} aria-label={STAGE[col.stage]}><VStack gap={2}><HStack justify="between" align="center"><Heading level={3}>{STAGE[col.stage]}</Heading><Text color="secondary" hasTabularNumbers>{col.count}</Text></HStack>
      <div className="lane" tabIndex={0} role="group" aria-label={`${STAGE[col.stage]} creators`}><VStack gap={2}>{col.items.slice(0, 20).map((c) => <Card key={c.id} padding={3}><VStack gap={1.5}><HStack justify="between" gap={2}><CreatorLink c={c} /><Text weight="semibold" hasTabularNumbers>{c.fit_score ?? "–"}</Text></HStack><Text type="supporting">{[c.country && meta?.countries[c.country], c.genres[0] && words(c.genres[0])].filter(Boolean).join(", ") || "Details unconfirmed"}</Text>
        {can("member") && !!c.allowed_stages?.length && <Selector label={`Move ${c.name}`} isLabelHidden size="sm" width="100%" placeholder="Move to" value={undefined} onChange={async (s) => { if (s && await act(() => api(`/creators/${c.id}/stage`, "POST", { stage: s }), `${c.name} moved to ${STAGE[s].toLowerCase()}`)) await mutate(); }} options={c.allowed_stages.map((s) => ({ value: s, label: STAGE[s] }))} />}</VStack></Card>)}
      {col.count > 20 && <Text type="supporting">Top 20 of {col.count} by score</Text>}{!col.count && <Text type="supporting">No creators</Text>}</VStack></div></VStack></section>)}</div>}</Load></Page>;
}
