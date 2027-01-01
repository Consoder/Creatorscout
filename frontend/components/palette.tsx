"use client";
import { CommandPalette } from "@astryxdesign/core/CommandPalette";
import { useRouter } from "next/navigation";
import { useEffect, useMemo, useRef, useState } from "react";
import { api } from "@/lib/api";
import type { Brief } from "@/lib/types";

/** Ctrl or Cmd + K: jump to a screen, or find a creator by name or title. */
export function Palette({ screens, open, setOpen }: { screens: { id: string; label: string }[]; open: boolean; setOpen: (o: boolean) => void }) {
  const router = useRouter(), [failed, setFailed] = useState(false), first = useRef<string | undefined>(undefined);
  useEffect(() => {
    const on = (e: KeyboardEvent) => { if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") { e.preventDefault(); setOpen(true); } };
    addEventListener("keydown", on);
    return () => removeEventListener("keydown", on);
  }, [setOpen]);
  // Astryx highlights nothing until an arrow key is pressed. Enter should still open the top result.
  useEffect(() => {
    if (!open) return;
    const on = (e: KeyboardEvent) => { if (e.key !== "Enter" || e.isComposing || !first.current || (e.target as HTMLElement).getAttribute("aria-activedescendant")) return; e.preventDefault(); e.stopPropagation(); setOpen(false); router.push(first.current); };
    addEventListener("keydown", on, true);
    return () => removeEventListener("keydown", on, true);
  }, [open, router, setOpen]);
  const source = useMemo(() => ({
    bootstrap: () => { first.current = undefined; return screens; },
    search: async (q: string) => {
      const hits = screens.filter((s) => s.label.toLowerCase().includes(q.toLowerCase()));
      first.current = hits[0]?.id;
      if (q.trim().length < 2) return hits;
      try { const r = await api<{ items: Brief[] }>(`/creators?limit=8&q=${encodeURIComponent(q)}`); setFailed(false); const all = [...hits, ...r.items.map((c) => ({ id: `/creators/${c.id}`, label: c.first_source === "demo" ? `${c.name} (fictional)` : c.name }))]; first.current = all[0]?.id; return all; }
      catch { setFailed(true); return hits; }
    },
  }), [screens]);
  return <CommandPalette isOpen={open} onOpenChange={setOpen} searchSource={source} label="Go to" emptySearchText={failed ? "Search is not responding. Try again" : "No screen or creator matches"} onValueChange={(id) => { setOpen(false); router.push(id); }} />;
}
