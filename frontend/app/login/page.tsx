"use client";
import { Banner } from "@astryxdesign/core/Banner";
import { Button } from "@astryxdesign/core/Button";
import { VStack } from "@astryxdesign/core/Stack";
import { TextInput } from "@astryxdesign/core/TextInput";
import { Check, X } from "lucide-react";
import Link from "next/link";
import { useEffect, useState, ViewTransition } from "react";
import { api, type ApiError } from "@/lib/api";
import { CAN, Face, ROLES } from "@/components/roles";
import type { Role } from "@/lib/types";

export default function Login() {
  const [email, setEmail] = useState(""), [password, setPassword] = useState(""), [code, setCode] = useState(""), [asked, setAsked] = useState(false), [error, setError] = useState(""), [busy, setBusy] = useState(""), [open, setOpen] = useState<Role[]>();
  useEffect(() => { api<{ roles: Role[] }>("/auth/demo").then((r) => setOpen(r.roles), () => setOpen([])); }, []);
  const enter = async (how: string, path: string, body?: unknown) => { setBusy(how); setError(""); try { await api(path, "POST", body); window.location.href = "/overview"; } catch (x) { const more = (x as ApiError).data?.code_needed === true; if (more && !asked) setAsked(true); else setError((x as Error).message); setBusy(""); } };
  const cards = ROLES.map((r, n) => ({ ...r, n })).filter((r) => open?.includes(r.id));
  return <ViewTransition name="screen" share="wipe" default="none"><main className="login"><header><Link href="/" className="mark">CreatorScout</Link><Link href="/">Main site</Link></header>
    <h1>{cards.length ? "Who do you want to be?" : "Sign in"}</h1>{error && <Banner status="error" title={error} />}
    {cards.length > 0 && <ul className="roles">{cards.map((r) => <li key={r.id} data-role={r.id}><Face {...r} /><div><h2>{r.name}</h2><p>{r.say}</p><ul>{CAN.map((c, i) => <li key={c} data-can={i <= r.n}>{i <= r.n ? <Check size={18} aria-label="Yes:" /> : <X size={18} aria-label="No:" />}<span>{c}</span></li>)}</ul></div>
      <button type="button" className="big" disabled={!!busy} onClick={() => void enter(r.id, `/auth/demo?role=${r.id}`)}>{busy === r.id ? "Opening" : `Enter as ${r.name}`}</button></li>)}</ul>}
    {open && <details className="own" open={!cards.length || undefined}><summary>I have my own account</summary><form onSubmit={(e) => { e.preventDefault(); void enter("own", "/auth/login", { email, password, code: code || undefined }); }}><VStack gap={3}>
      <TextInput label="Email" type="email" autoComplete="username" width="100%" value={email} onChange={setEmail} />
      <TextInput label="Password" type="password" autoComplete="current-password" width="100%" value={password} onChange={setPassword} />
      {asked && <TextInput label="Code from your phone" description="Or one of your spare codes." autoComplete="one-time-code" hasAutoFocus width="100%" value={code} onChange={setCode} />}
      <Button type="submit" variant="primary" label="Sign in" width="100%" isLoading={busy === "own"} /><Link href="/forgot">I forgot my password</Link></VStack></form></details>}</main></ViewTransition>;
}
