"use client";
import { Banner } from "@astryxdesign/core/Banner";
import { Button } from "@astryxdesign/core/Button";
import { VStack } from "@astryxdesign/core/Stack";
import { TextInput } from "@astryxdesign/core/TextInput";
import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { api } from "@/lib/api";

/** The word in the link comes after "#", so it is never sent to a server by itself. It is taken out of the address at once. */
export default function Reset() {
  const token = useRef(""), [ready, setReady] = useState<boolean>(), [password, setPassword] = useState(""), [done, setDone] = useState(false), [busy, setBusy] = useState(false), [error, setError] = useState("");
  useEffect(() => { if (!token.current) { token.current = window.location.hash.slice(1); window.history.replaceState(null, "", "/reset"); } setReady(!!token.current); }, []);
  const save = async () => { setBusy(true); setError(""); try { await api("/auth/reset", "POST", { token: token.current, password }); setDone(true); } catch (e) { setError((e as Error).message); } setBusy(false); };
  return <main className="login"><header><Link href="/" className="mark">CreatorScout</Link><Link href="/login">Sign in</Link></header><h1>{done ? "All done" : "Choose a new password"}</h1>{error && <Banner status="error" title={error} endContent={<Link href="/forgot">Ask for a new link</Link>} />}
    {done ? <><Banner status="success" title="Your new password works now" description="You were signed out everywhere else." /><Link className="big" href="/login">Sign in</Link></>
      : ready === false ? <><Banner status="warning" title="This link is not complete" description="Open the whole link from the email." /><Link className="big" href="/forgot">Ask for a new link</Link></>
      : ready && <form onSubmit={(e) => { e.preventDefault(); void save(); }}><VStack gap={3}><TextInput label="New password" type="password" autoComplete="new-password" description="At least 10 characters." width="100%" value={password} onChange={setPassword} /><Button type="submit" variant="primary" label="Save" width="100%" isDisabled={password.length < 10} isLoading={busy} /></VStack></form>}</main>;
}
