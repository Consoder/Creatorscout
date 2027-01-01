export const STAGE: Record<string, string> = {
  discovered: "Discovered", researching: "Researched", qualified: "Qualified", approved: "Approved", contacted: "Contacted", replied: "Replied",
  interested: "Interested", meeting: "Meeting scheduled", onboarding: "Onboarding", onboarded: "Onboarded", active: "Active creator", rejected: "Not proceeding",
};
export const PRIORITY: Record<string, string> = { high: "High", medium: "Medium", low: "Low", needs_verification: "Needs verification", unscored: "Not scored" };
export const CATEGORY: Record<string, string> = {
  interested: "Interested", requests_info: "Wants information", not_interested: "Not interested", requests_meeting: "Wants a meeting", wrong_contact: "Wrong contact", opt_out: "Opted out", unclear: "Unclear",
  writing_support: "Writing support", platform_question: "Platform question", payment_question: "Payment question", feedback: "Feedback", showcase: "Sharing work", chat: "Chat",
};
export const REPLY_CATEGORIES = ["interested", "requests_info", "requests_meeting", "not_interested", "wrong_contact", "opt_out", "unclear"];
export const SOURCE: Record<string, string> = { wikidata: "Wikidata", openlibrary: "Open Library", googlebooks: "Google Books", csv: "CSV import", website: "Author website", manual: "Team check", demo: "Fictional demo record" };
export const TASK: Record<string, string> = { research: "Research", verify: "Verify", followup: "Follow-up", meeting: "Meeting", reply: "Reply", community: "Community", duplicate: "Duplicate", general: "General" };
export const VARIANT: Record<string, string> = { work_led: "Opens with a work", genre_led: "Opens with the genre" };

export const words = (s: string) => { const t = s.replace(/[_.]/g, " "); return t.charAt(0).toUpperCase() + t.slice(1); };
export const pct = (n: number | null | undefined) => (n == null ? "–" : `${n % 1 ? n.toFixed(1) : n}%`);
export const date = (s: string) => new Date(s).toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" });
export const options = (m: Record<string, string>) => Object.entries(m).map(([value, label]) => ({ value, label }));

export function ago(s: string, now = Date.now()) {
  const m = Math.round((now - new Date(s).getTime()) / 60000);
  if (m < 1) return "just now";
  if (m < 60) return `${m} min ago`;
  if (m < 1440) return `${Math.round(m / 60)} h ago`;
  return m < 43200 ? `${Math.round(m / 1440)} d ago` : date(s);
}
/** How a piece of text was produced, in words a reader can trust. */
export function author(by: string | null | undefined) {
  if (!by) return "";
  const edited = by.includes(", edited") ? ", then edited by the team" : "";
  const core = by.split(", edited")[0];
  if (core === "template") return `Written from a template, no AI${edited}`;
  if (core.startsWith("rule")) return "Matched by a fixed rule";
  if (core.startsWith("person:")) return `Set by ${core.slice(7)}`;
  return `Written by AI (${core.replace(/^ai:/, "").split("/").pop()})${edited}`;
}
/** How a category was chosen. */
export const decided = (by: string | null | undefined) => (by === "template" ? "Matched by a fixed rule" : author(by).replace("Written by", "Sorted by"));
/** Only http(s) links are followed. CSV rows and anything else show as plain text. */
export const safeUrl = (u: string | null | undefined) => (u && /^https?:\/\//i.test(u) ? u : null);
