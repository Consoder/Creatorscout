"use client";
import { Banner } from "@astryxdesign/core/Banner";
import { Button } from "@astryxdesign/core/Button";
import { VStack } from "@astryxdesign/core/Stack";
import { TextInput } from "@astryxdesign/core/TextInput";
import Link from "next/link";
import { useState } from "react";
import { api } from "@/lib/api";

export default function Forgot() {
  const [email, setEmail] = useState(""), [sent, setSent] = useState(false), [busy, setBusy] = useState(false), [error, setError] = useState("");
  const send = async () => { setBusy(true); setError(""); try { await api("/auth/forgot", "POST", { email }); setSent(true); } catch (e) { setError((e as Error).message); } setBusy(false); };
  return <main className="login"><header><Link href="/" className="mark">CreatorScout</Link><Link href="/login">Sign in</Link></header><h1>Forgot your password?</h1>{error && <Banner status="error" title={error} />}
    {sent ? <Banner status="success" title="Look in your email" description="If there is an account with this email, a link is on its way. No email after ten minutes? Ask your admin for a link." />
      : <form onSubmit={(e) => { e.preventDefault(); void send(); }}><VStack gap={3}><TextInput label="Email" type="email" autoComplete="username" width="100%" value={email} onChange={setEmail} /><Button type="submit" variant="primary" label="Send me a link" width="100%" isDisabled={!/.@./.test(email)} isLoading={busy} /></VStack></form>}</main>;
}
