"use client";
import Image from "next/image";
import { useState } from "react";
import type { Brief } from "@/lib/types";

/** All dark enough for white lettering. */
const CLOTH = ["#b93a2b", "#1f7a63", "#8a6100", "#3d4fa3", "#8c3b58", "#2a6894"];
/** The author's best known book, as Open Library has it. Until it loads, or without one, a plain cloth binding with the author's name. */
export function Cover({ c, small = false }: { c: Pick<Brief, "id" | "name" | "cover">; small?: boolean }) {
  const [broken, setBroken] = useState(false);
  const words = c.name.split(/\s+/), initials = `${words[0]?.[0] ?? ""}${words.length > 1 ? words[words.length - 1][0] : ""}`;
  return <span className={small ? "cover small" : "cover"} style={{ background: CLOTH[c.id % CLOTH.length] }}><b aria-hidden="true">{small ? initials : words.map((w, i) => <i key={i}>{w}</i>)}</b>
    {c.cover && !broken && <Image src={`https://covers.openlibrary.org/b/id/${c.cover.id}-M.jpg?default=false`} alt={small ? "" : `Cover of ${c.cover.title}`} fill sizes={small ? "30px" : "180px"} loading={small ? "lazy" : "eager"} onError={() => setBroken(true)} />}</span>;
}
