"use client";
import { HStack, VStack } from "@astryxdesign/core/Stack";
import { Text } from "@astryxdesign/core/Text";
import { pct, STAGE } from "@/lib/format";
import type { FunnelRow } from "@/lib/types";

/** Solid is recorded activity, hatched is demo activity. */
export function Funnel({ rows }: { rows: FunnelRow[] }) {
  const max = Math.max(1, rows[0]?.count ?? 1), sim = rows.some((r) => r.simulated);
  return <VStack gap={2}><table style={{ width: "100%", borderCollapse: "collapse" }}><thead><tr><th style={{ width: 150, textAlign: "start" }}><Text type="supporting">Stage reached</Text></th><th /><th style={{ textAlign: "end" }}><Text type="supporting">Creators</Text></th><th className="roomy" style={{ textAlign: "end", minWidth: 80 }}><Text type="supporting">Continued</Text></th></tr></thead><tbody>{rows.map((r) => {
    const real = r.count - r.simulated;
    return <tr key={r.stage} title={`${STAGE[r.stage]}: ${r.count} creators${r.simulated ? `, ${r.simulated} through simulated activity` : ""}`}><th scope="row" style={{ textAlign: "start", padding: "5px 0" }}><Text textWrap="nowrap">{STAGE[r.stage]}</Text></th>
      <td style={{ paddingInline: 12, width: "100%" }}><div className="bars">{real > 0 && <div className="bar" style={{ width: `${(100 * real) / max}%`, borderRadius: r.simulated ? 0 : undefined }} />}{r.simulated > 0 && <div className="bar hatch" style={{ width: `${(100 * r.simulated) / max}%`, minWidth: 4 }} />}</div></td>
      <td style={{ textAlign: "end" }}><Text weight="semibold" hasTabularNumbers>{r.count}</Text></td><td className="roomy" style={{ textAlign: "end" }}><Text color="secondary" hasTabularNumbers>{pct(r.from_previous)}</Text></td></tr>;
  })}</tbody></table>{sim && <HStack gap={4}><Text type="supporting"><i className="swatch" style={{ background: "#a9c3ff" }} />Recorded</Text><Text type="supporting"><i className="swatch hatch" />Simulated for the demo</Text></HStack>}</VStack>;
}
