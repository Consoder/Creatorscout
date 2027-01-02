"use client";
import { AppShell } from "@astryxdesign/core/AppShell";
import { Button } from "@astryxdesign/core/Button";
import { Link } from "@astryxdesign/core/Link";
import { Popover } from "@astryxdesign/core/Popover";
import { SideNav, SideNavHeading, SideNavItem, SideNavSection } from "@astryxdesign/core/SideNav";
import { HStack, VStack } from "@astryxdesign/core/Stack";
import { Text } from "@astryxdesign/core/Text";
import { ArrowLeft, BarChart3, Bell, BookOpen, CheckSquare, CircleHelp, Columns3, Ellipsis, House, LogOut, Mail, MessagesSquare, Microscope, Radar, Search, Settings, Users } from "lucide-react";
import { usePathname } from "next/navigation";
import { useState, ViewTransition } from "react";
import { api, useApi, useMe } from "@/lib/api";
import { ago } from "@/lib/format";
import { Guide, useGuide } from "./guide";
import { JobNumber, JOBS } from "./jobs";
import { Palette } from "./palette";
import { Face, ROLES } from "./roles";
import type { Role } from "@/lib/types";

/** Everything beyond the four jobs, kept shut until someone asks for it. */
const MORE: [string, string, typeof Bell][] = [["/creators", "Creators", BookOpen], ["/campaigns", "Campaigns", Radar], ["/research", "Research queue", Microscope], ["/outreach", "Outreach", Mail], ["/conversations", "Conversations", MessagesSquare], ["/pipeline", "Pipeline", Columns3], ["/community", "Community", Users], ["/tasks", "Tasks", CheckSquare], ["/analytics", "Analytics", BarChart3], ["/settings", "Settings", Settings]];
/** The menu holds what the role works with. Everything stays readable by its address, and the server decides what may change. */
const HIDDEN: Record<Role, string[]> = { viewer: ["/research", "/outreach", "/conversations", "/community", "/tasks", "/settings"], member: ["/outreach", "/settings"], manager: [], admin: [] };
const SCREENS = [{ id: "/overview", label: "Home" }, ...JOBS.map((j) => ({ id: j.href, label: j.name })), ...MORE.map(([id, label]) => ({ id, label }))];
type Notes = { unread: number; items: { id: number; title: string; link: string | null; created_at: string }[] };

function Notifications({ notes, onOpen }: { notes?: Notes; onOpen: () => void }) {
  return <Popover label="Notifications" width={340} placement="above" onOpenChange={(o) => { if (o) onOpen(); }} content={
    <div style={{ maxHeight: 380, overflowY: "auto" }}>{notes?.items.length ? <ul className="rows">{notes.items.map((n) => <li key={n.id}><VStack gap={0.5}>{n.link ? <Link href={n.link}>{n.title}</Link> : <Text>{n.title}</Text>}<Text type="supporting">{ago(n.created_at)}</Text></VStack></li>)}</ul> : <Text>No notifications yet.</Text>}</div>}>
    <Button label={`Notifications${notes?.unread ? `, ${notes.unread} unread` : ""}`} variant="ghost" size="sm" icon={<Bell size={16} />}>Notifications</Button>
  </Popover>;
}

export function Shell({ children }: { children: React.ReactNode }) {
  const path = usePathname(), [find, setFind] = useState(false), { me, error, can } = useMe(), guide = useGuide();
  const notes = useApi<Notes>(me ? "/notifications" : null, { refreshInterval: 20000 });
  if (!me) return <VStack align="center" vAlign="center" height="100dvh"><Text color="secondary">{error && error.status !== 401 ? error.message : "Loading CreatorScout"}</Text></VStack>;
  const more = MORE.filter(([href]) => !HIDDEN[me.role].includes(href)), who = ROLES.findIndex((r) => r.id === me.role);
  const inMore = more.some(([href]) => path.startsWith(href));
  const item = (href: string, label: string, Icon: typeof Bell) => <SideNavItem key={href} href={href} label={label} icon={<Icon size={16} />} isSelected={path.startsWith(href)} />;
  return <AppShell contentPadding={6} sideNav={
    <SideNav className="rail" header={<SideNavHeading heading="CreatorScout" headingHref="/overview" />} footer={<VStack gap={2}>
      <HStack><Button label="Search" variant="ghost" size="sm" icon={<Search size={16} />} tooltip="Ctrl K" onClick={() => setFind(true)} /></HStack><HStack><Button label="How this works" variant="ghost" size="sm" icon={<CircleHelp size={16} />} onClick={() => guide.go(0)} /></HStack>
      <Notifications notes={notes.data} onOpen={() => { if (notes.data?.unread && can("member")) void notes.mutate(async (old) => { await api("/notifications/read", "POST"); return old && { ...old, unread: 0 }; }, { optimisticData: (old) => ({ items: old?.items ?? [], unread: 0 }), rollbackOnError: true }).catch(() => undefined); }} />
      <HStack justify="between" align="center" gap={2}><span className="who" data-role={me.role}><Face {...ROLES[who]} n={who} /></span><VStack><Text weight="semibold">{me.name}</Text><Text type="supporting">{me.role === "viewer" ? "Looking around, read only" : `Signed in as ${me.role}`}</Text><HStack gap={3}><Link href="/login" size="sm">Change role</Link><Link href="/settings?tab=account" size="sm">Account</Link></HStack></VStack><Button label="Sign out" isIconOnly variant="ghost" size="sm" icon={<LogOut size={16} />} tooltip="Sign out" clickAction={async () => { await api("/auth/logout", "POST"); window.location.href = "/login"; }} /></HStack></VStack>}>
      <SideNavSection title="Site" isHeaderHidden><SideNavItem href="/" label="Main site" icon={<ArrowLeft size={16} />} /></SideNavSection>
      <SideNavSection title="Jobs" isHeaderHidden>{item("/overview", "Home", House)}{JOBS.map((j, i) => <SideNavItem key={j.id} href={j.href} label={j.name} icon={<JobNumber n={i} />} isSelected={path.startsWith(j.href)} />)}</SideNavSection>
      <SideNavSection title="Everything else" isHeaderHidden><SideNavItem key={String(inMore)} label="More" icon={<Ellipsis size={16} />} collapsible={{ defaultIsCollapsed: !inMore }}>{more.map((i) => item(...i))}</SideNavItem></SideNavSection>
    </SideNav>}><Palette screens={SCREENS} open={find} setOpen={setFind} /><ViewTransition key={path} name="screen" share="wipe" default="none">{children}</ViewTransition><Guide {...guide} readOnly={me.role === "viewer"} /></AppShell>;
}
