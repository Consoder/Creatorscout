"use client";
import { Banner } from "@astryxdesign/core/Banner";
import { Button } from "@astryxdesign/core/Button";
import { HStack, VStack } from "@astryxdesign/core/Stack";
import { Text } from "@astryxdesign/core/Text";
import { TextInput } from "@astryxdesign/core/TextInput";
import { useState } from "react";
import { api, useAct, useApi, useMe } from "@/lib/api";
import { ago } from "@/lib/format";
import { Load, Panel } from "./kit";

type Device = { id: number; device: string; seen_at: string; this_one: boolean };
function Devices() {
  const { data, error, mutate } = useApi<Device[]>("/auth/sessions"), act = useAct();
  return <Load data={data} error={error} retry={mutate}>{(rows) => <Panel title="Where you are signed in" side={rows.length > 1 && <Button size="sm" label="Sign out the others" clickAction={async () => { await act(() => api("/auth/sessions", "DELETE"), "Signed out everywhere else"); await mutate(); }} />}>
    <ul className="rows">{rows.map((d) => <li key={d.id}><HStack justify="between" align="center" gap={3}><VStack><Text weight="medium">{d.device}</Text><Text type="supporting">{d.this_one ? "This one" : `Used ${ago(d.seen_at)}`}</Text></VStack>{!d.this_one && <Button size="sm" label="Sign out" clickAction={async () => { await act(() => api(`/auth/sessions/${d.id}`, "DELETE"), "Signed out"); await mutate(); }} />}</HStack></li>)}</ul></Panel>}</Load>;
}
function NewPassword() {
  const [f, setF] = useState({ current: "", password: "" }), act = useAct();
  return <Panel title="Change password"><TextInput label="Password now" type="password" autoComplete="current-password" width="100%" value={f.current} onChange={(current) => setF({ ...f, current })} /><TextInput label="New password" type="password" autoComplete="new-password" description="At least 10 characters." width="100%" value={f.password} onChange={(password) => setF({ ...f, password })} />
    <HStack><Button variant="primary" label="Change password" isDisabled={!f.current || f.password.length < 10} clickAction={async () => { if (await act(async () => { await api("/auth/password", "POST", f); return true; }, "Password changed. Other devices were signed out")) setF({ current: "", password: "" }); }} /></HStack></Panel>;
}
/** A second step at sign-in: a code from the phone. */
function TwoStep({ on, refresh }: { on: boolean; refresh: () => unknown }) {
  const [password, setPassword] = useState(""), [code, setCode] = useState(""), [key, setKey] = useState<{ key: string; qr: string }>(), [spare, setSpare] = useState<string[]>(), act = useAct();
  const clear = () => { setPassword(""); setCode(""); setKey(undefined); };
  const secret = <TextInput label="Your password" type="password" autoComplete="current-password" width="100%" value={password} onChange={setPassword} />, number = <TextInput label="Code from your phone" autoComplete="one-time-code" width="100%" value={code} onChange={setCode} />;
  if (spare) return <Panel title="Two-step sign-in is on"><Banner status="warning" title="Save these spare codes now" description="Each works once, if you lose your phone. They are not shown again." /><pre className="spare">{spare.join("\n")}</pre><HStack><Button variant="primary" label="I saved them" onClick={() => { setSpare(undefined); void refresh(); }} /></HStack></Panel>;
  if (on) return <Panel title="Two-step sign-in" side="On"><Text>You need your password and your phone to sign in.</Text>{secret}{number}<HStack><Button label="Turn off" isDisabled={!password || code.length < 6} clickAction={async () => { if (await act(async () => { await api("/auth/two-step/off", "POST", { password, code }); return true; }, "Two-step sign-in is off")) { clear(); await refresh(); } }} /></HStack></Panel>;
  if (key) return <Panel title="Two-step sign-in" side="Almost there"><Text>1. Open an authenticator app and scan this picture.</Text><img className="qr" src={key.qr} alt="Picture to scan with an authenticator app" width={205} height={205} /><Text type="supporting">Can&apos;t scan? Type this key: <span className="key">{key.key.match(/.{1,4}/g)!.join(" ")}</span></Text><Text>2. Type the code it shows.</Text>{number}
    <HStack gap={2}><Button variant="primary" label="Turn on" isDisabled={code.length < 6} clickAction={async () => { const r = await act(() => api<{ spare_codes: string[] }>("/auth/two-step/confirm", "POST", { code })); if (r) { clear(); setSpare(r.spare_codes); } }} /><Button label="Cancel" onClick={clear} /></HStack></Panel>;
  return <Panel title="Two-step sign-in" side="Off"><Text>Add your phone as a second lock. A stolen password is then not enough.</Text>{secret}<HStack><Button variant="primary" label="Set up" isDisabled={!password} clickAction={async () => { const r = await act(() => api<{ key: string; qr: string }>("/auth/two-step/start", "POST", { password })); if (r) setKey(r); }} /></HStack></Panel>;
}
export function Account() {
  const { me, refresh } = useMe(), act = useAct();
  if (!me) return null;
  if (me.workspace?.kind === "demo" || me.demo) return <Panel title="This is the open demo"><Text>{me.workspace?.kind === "demo" ? "You have your own copy. Nobody else sees what you change." : "This account is shared, so its password can't be changed."}</Text>{me.workspace?.kind === "demo" && <HStack><Button label="Start over with a fresh copy" clickAction={async () => { if (await act(async () => { await api("/auth/demo/reset", "POST"); return true; })) window.location.href = "/overview"; }} /></HStack>}</Panel>;
  return <div className="split"><VStack gap={4}><Devices /><NewPassword /></VStack><TwoStep on={!!me.mfa_on} refresh={refresh} /></div>;
}
