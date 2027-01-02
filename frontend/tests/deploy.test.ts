import { spawn } from "node:child_process";
import { mkdtempSync, readFileSync, writeFileSync } from "node:fs";
import { createServer, type Server } from "node:http";
import { tmpdir } from "node:os";
import { join, resolve } from "node:path";
import { afterEach, expect, test } from "vitest";

/** A pretend site, and a pretend `vercel` command that changes which version it shows. */
let server: Server | undefined;
afterEach(() => { server?.close(); });
async function deploy(next: "good" | "bad", fails = false) {
  const dir = mkdtempSync(join(tmpdir(), "deploy-")), live = join(dir, "live"), log = join(dir, "log"), cmd = join(dir, "vercel.mjs");
  writeFileSync(live, "good"); writeFileSync(log, "");
  writeFileSync(cmd, `import { appendFileSync, writeFileSync } from "node:fs"; const a = process.argv[2]; appendFileSync(${JSON.stringify(log)}, a + " "); if (${fails}) process.exit(1); writeFileSync(${JSON.stringify(live)}, a === "deploy" ? ${JSON.stringify(next)} : "good");`);
  server = createServer((q, r) => { const ok = readFileSync(live, "utf8") === "good"; r.statusCode = q.url === "/api/health" && !ok ? 500 : 200; r.end(q.url === "/api/health" ? '{"status":"ok"}' : q.url === "/api/ask" ? '{"answer":"CreatorScout helps you find story writers."}' : "CreatorScout"); });
  await new Promise<void>((ok) => server!.listen(0, "127.0.0.1", ok));
  const p = spawn(process.execPath, [resolve(__dirname, "../../scripts/deploy.mjs"), `http://127.0.0.1:${(server.address() as { port: number }).port}`], { env: { ...process.env, VERCEL_CMD: `"${process.execPath}" "${cmd}"`, PAUSE: "10" } });
  const code = await new Promise((ok) => p.on("exit", ok));
  return { code, ran: readFileSync(log, "utf8").trim(), live: readFileSync(live, "utf8") };
}
test("a good version stays live", async () => expect(await deploy("good")).toEqual({ code: 0, ran: "deploy", live: "good" }), 30000);
test("a broken version is taken back by itself", async () => expect(await deploy("bad")).toEqual({ code: 1, ran: "deploy rollback", live: "good" }), 30000);
test("a deploy that fails changes nothing", async () => expect(await deploy("bad", true)).toEqual({ code: 1, ran: "deploy", live: "good" }), 30000);
