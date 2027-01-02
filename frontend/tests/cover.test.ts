import sharp from "sharp";
import { afterEach, expect, test, vi } from "vitest";
import { GET } from "@/app/cover/[id]/[size]/route";

const ask = (id: string, size: string) => GET(new Request("http://x/"), { params: Promise.resolve({ id, size }) });
afterEach(() => vi.unstubAllGlobals());

test("a cover becomes a small WebP that may be kept for a month", async () => {
  const jpg = await sharp({ create: { width: 180, height: 270, channels: 3, background: "#1f7a63" } }).jpeg().toBuffer();
  const get = vi.fn(async (_: string) => new Response(new Uint8Array(jpg)));
  vi.stubGlobal("fetch", get);
  const r = await ask("975427", "s"), seen = await sharp(await r.arrayBuffer()).metadata();
  expect([r.status, r.headers.get("content-type"), seen.format, seen.width]).toEqual([200, "image/webp", "webp", 64]);
  expect(r.headers.get("cache-control")).toContain("max-age=2592000");
  expect(get.mock.calls[0][0]).toBe("https://covers.openlibrary.org/b/id/975427-M.jpg?default=false");
});
test("nothing but a number and a known size is ever fetched", async () => {
  const get = vi.fn(); vi.stubGlobal("fetch", get);
  for (const [id, size] of [["../../x", "s"], ["1@evil.test", "s"], ["", "s"], ["5", "xl"], ["5", "constructor"]]) expect((await ask(id, size)).status).toBe(404);
  expect(get).not.toHaveBeenCalled();
});
test("a missing cover, a broken one and a server that is down give no picture and are not kept for long", async () => {
  for (const [answer, status] of [[async () => new Response(null, { status: 404 }), 404], [async () => new Response("not a picture"), 502], [async () => { throw new Error("down"); }, 502], [async () => new Response(null, { status: 503 }), 502]] as const) {
    vi.stubGlobal("fetch", answer);
    const r = await ask("5", "m"); expect(r.status).toBe(status); expect(r.headers.get("cache-control")).not.toContain("2592000");
  }
});
