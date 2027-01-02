/** Puts the site live, looks at it, and puts the old one back if the new one is broken.
 *
 *    node scripts/deploy.mjs https://creatorscout-ai.vercel.app
 *
 *  Move the database first (docs/OPERATIONS.md). A rollback brings back the old code, not the old database. */
import { spawnSync } from "node:child_process";

const site = process.argv[2]?.replace(/\/$/, ""), cli = process.env.VERCEL_CMD ?? "vercel", scope = process.env.VERCEL_SCOPE, pause = Number(process.env.PAUSE ?? 5000);
if (!site) { console.error("Say which address to check, such as https://example.vercel.app"); process.exit(2); }
const vercel = (args) => {
  const all = `${cli} ${args} --yes${scope ? ` --scope ${JSON.stringify(scope)}` : ""}`;
  return spawnSync(all, { shell: true, stdio: ["ignore", "inherit", "inherit"], env: { ...process.env, CI: "1" } }).status === 0;
};
const LOOKS = [
  ["the home page", () => fetch(`${site}/`), async (r) => (await r.text()).includes("CreatorScout")],
  ["the sign-in page", () => fetch(`${site}/login`), async () => true],
  ["the server and its database", () => fetch(`${site}/api/health`), async (r) => (await r.json()).status === "ok"],
  ["the helper", () => fetch(`${site}/api/ask`, { method: "POST", headers: { "Content-Type": "application/json" }, body: '{"question":"what is this"}' }), async (r) => (await r.json()).answer.length > 20],
];
/** Each page gets three tries, because the first visit may have to start a server. */
async function broken() {
  for (const [name, get, good] of LOOKS) {
    let why = "";
    for (let i = 0; i < 3; i++) {
      if (i) await new Promise((ok) => setTimeout(ok, pause));
      try { const r = await Promise.race([get(), new Promise((_, no) => setTimeout(() => no(new Error("no answer in 30 seconds")), 30000).unref())]); why = !r.ok ? `status ${r.status}` : (await good(r)) ? "" : "unexpected content"; } catch (e) { why = e.message; }
      if (!why) break;
    }
    if (why) return `${name}: ${why}`;
    console.log(`Good: ${name}`);
  }
}

const before = await broken();
if (before) console.log(`Note: the site already has a problem now. ${before}`);
if (!vercel("deploy --prod")) { console.error("The deploy failed. The old version is still live."); process.exit(1); }
const after = await broken();
if (!after) { console.log("The new version is live and works."); process.exit(0); }
console.error(`The new version is broken. ${after}`);
if (!vercel("rollback")) { console.error("Could not go back by itself. Run: vercel rollback"); process.exit(3); }
const still = await broken();
console.error(still ? `The old version is back, but ${still}` : "The old version is back and works.");
process.exit(still ? 3 : 1);
