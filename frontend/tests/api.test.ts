import { afterEach, expect, test, vi } from "vitest";
import { api } from "@/lib/api";

const ok = () => new Response("{}", { status: 200 });
afterEach(() => vi.unstubAllGlobals());

test("a lost connection is tried once more, with the same key", async () => {
  const sent: string[] = [];
  vi.stubGlobal("fetch", vi.fn(async (_: string, o: RequestInit) => { sent.push((o.headers as Record<string, string>)["Idempotency-Key"]); if (sent.length === 1) throw new TypeError("lost"); return ok(); }));
  await api("/campaigns", "POST", { a: 1 });
  expect(sent).toHaveLength(2);
  expect(sent[0]).toMatch(/^[0-9a-f]{32}$/);
  expect(sent[1]).toBe(sent[0]);
});

test("two actions have two keys, and only a POST is repeated", async () => {
  const f = vi.fn(async () => ok()); vi.stubGlobal("fetch", f);
  await api("/a", "POST"); await api("/a", "POST");
  const keys = (f.mock.calls as unknown as [string, RequestInit][]).map((c) => (c[1].headers as Record<string, string>)["Idempotency-Key"]);
  expect(new Set(keys).size).toBe(2);
  const g = vi.fn(async () => { throw new TypeError("lost"); }); vi.stubGlobal("fetch", g);
  await expect(api("/a")).rejects.toThrow("lost");
  await expect(api("/auth/login", "POST", {})).rejects.toThrow("lost");
  expect(g).toHaveBeenCalledTimes(2);
});
