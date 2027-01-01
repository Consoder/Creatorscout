"use client";
import { EmptyState } from "@astryxdesign/core/EmptyState";
import { Drawer, Loupe, Plug, Query, Settle } from "@lucasmarkes/hairline/react";

const ART = { drawer: Drawer, loupe: Loupe, plug: Plug, query: Query, settle: Settle };
/** An empty screen: what is missing, what to do, and a line figure that answers the pointer. */
export function Empty({ art, ...rest }: { art: keyof typeof ART; title: string; description?: string; actions?: React.ReactNode }) {
  const Art = ART[art];
  return <div className="empty"><div className="empty-art" aria-hidden="true"><Art theme="light" /></div><EmptyState {...rest} /></div>;
}
