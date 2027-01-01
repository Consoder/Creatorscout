"use client";
import { useState } from "react";

/** One click into the read-only demo. Someone already signed in keeps their own account. */
export async function enterDemo() {
  const me = await fetch("/api/auth/me").catch(() => null);
  const ok = me?.ok || (await fetch("/api/auth/demo", { method: "POST" }).catch(() => null))?.ok;
  window.location.href = ok ? "/overview" : "/login";
}
export function OpenDemo() {
  const [busy, setBusy] = useState(false);
  return <button type="button" className="cta" disabled={busy} onClick={() => { setBusy(true); void enterDemo(); }}>{busy ? "Opening…" : "Open the demo"}</button>;
}
