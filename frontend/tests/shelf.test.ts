import { describe, expect, it } from "vitest";
import { type Book, DEPTH, fit, LIFT, place, rise, workBooks } from "@/lib/shelf";
import { DEMO_BOOKS } from "@/lib/landing";
import type { Work } from "@/lib/types";

const book = (n: number): Book => ({ key: n, title: `Book ${n}`, caption: "", tall: 0.5, thick: 0.5 });
describe("shelf", () => {
  it("only places books that fit, without overlap", () => {
    const p = place(Array.from({ length: 99 }, (_, i) => book(i)), 600, 230);
    expect(p.length).toBeGreaterThan(5); expect(p.length).toBeLessThan(99);
    p.forEach((b, i) => { expect(b.x + b.w + DEPTH.x).toBeLessThanOrEqual(600); if (i) expect(b.x).toBeGreaterThanOrEqual(p[i - 1].x + p[i - 1].w); expect(b.h + LIFT + DEPTH.y).toBeLessThan(230); });
    expect(place([book(1)], 0, 230)).toEqual([]);
  });
  it("fills a full shelf to its right edge, and leaves a short one alone", () => {
    for (const width of [320, 390, 768, 1366, 1920]) { const last = place(Array.from({ length: 99 }, (_, i) => book(i)), width, 230).at(-1)!; expect(last.x + last.w + DEPTH.x).toBe(width); }
    const wide = place(DEMO_BOOKS, 3840, 400).at(-1)!; expect(wide.x + wide.w + DEPTH.x).toBe(3840);
    expect(place([book(1), book(2)], 900, 230)[1].w).toBe(place([book(1)], 900, 230)[0].w);
  });
  it("lifts the nearest book most", () => { expect(rise(0)).toBe(LIFT); expect(rise(40)).toBeLessThan(rise(10)); expect(rise(400)).toBeLessThan(0.01); });
  it("copes with works that have no year", () => { const b = workBooks([{ id: 1, title: "A", year: null }, { id: 2, title: "B", year: 2001 }] as Work[]); expect(b[0].caption).toBe("Year unknown"); expect(b.every((x) => Number.isFinite(x.tall))).toBe(true); });
  it("shortens long titles", () => { expect(fit("Short", 200)).toBe("Short"); expect(fit("A very long title that cannot fit here", 100)).toMatch(/…$/); });
});
