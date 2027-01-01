import type { Role } from "@/lib/types";

/** The same four lines on every card, so the difference between two roles is the place where the ticks stop. */
export const CAN = ["See writers and letters", "Find and choose writers", "Say yes to letters", "Change the scoring"];
export const ROLES: { id: Role; name: string; say: string; coat: string; hair: string }[] = [
  { id: "viewer", name: "Guest", say: "Just look around.", coat: "#173f8f", hair: "#5b3420" },
  { id: "member", name: "Member", say: "Find writers and get their letters ready.", coat: "#f0b73a", hair: "#1d1d26" },
  { id: "manager", name: "Manager", say: "Check each letter and say yes.", coat: "#0b2152", hair: "#8a4b22" },
  { id: "admin", name: "Admin", say: "Run the whole thing.", coat: "#b93a2b", hair: "#3b3b46" },
];
export const Face = ({ coat, hair, n }: { coat: string; hair: string; n: number }) => <svg viewBox="0 0 120 92" aria-hidden="true"><path d="M24 92V80a36 36 0 0 1 72 0v12z" fill={coat} /><circle cx="60" cy="32" r="23" fill="#f3c9a5" /><path d="M36 34a24 24 0 0 1 48-4q-12 1-22-7-8 10-26 11z" fill={hair} /><circle cx="52" cy="35" r="2.4" fill="#0b2152" /><circle cx="68" cy="35" r="2.4" fill="#0b2152" /><path d="M52 43q8 7 16 0" stroke="#0b2152" strokeWidth="2.4" fill="none" strokeLinecap="round" />
  {n === 0 && <g fill="none" stroke="#0b2152" strokeWidth="2.4"><circle cx="51" cy="35" r="8" /><circle cx="69" cy="35" r="8" /></g>}{n === 1 && <path d="M82 78l7 8M84 73a7 7 0 1 1-14 0 7 7 0 0 1 14 0z" stroke="#0b2152" strokeWidth="4" fill="none" strokeLinecap="round" />}{n === 2 && <path d="M70 74l6 7 12-14" stroke="#fff" strokeWidth="5" fill="none" strokeLinecap="round" strokeLinejoin="round" />}{n === 3 && <path d="M40 15l4-13 9 7 7-9 7 9 9-7 4 13z" fill="#fff" stroke="#0b2152" strokeWidth="2.4" strokeLinejoin="round" />}</svg>;


/** What each role sees first on Home: its own question, and its own jobs in front. */
export const HOME: Record<Role, { ask: string; mine: string[] }> = {
  viewer: { ask: "Open a book. Look inside.", mine: [] },
  member: { ask: "Find good writers.", mine: ["find", "choose"] },
  manager: { ask: "Are these letters good?", mine: ["send", "read"] },
  admin: { ask: "Is everything going well?", mine: [] },
};
