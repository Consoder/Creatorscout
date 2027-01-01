import { expect, it } from "vitest";
import { CLOTHS, cloths } from "@/lib/cloth";

const light = (hex: string) => { const [r, g, b] = [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16) / 255).map((v) => (v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4)); return 0.2126 * r + 0.7152 * g + 0.0722 * b; };
it("gives every binding readable lettering", () => { for (const [cloth, letter] of CLOTHS) { const [hi, lo] = [light(cloth), light(letter)].sort((a, b) => b - a); expect((hi + 0.05) / (lo + 0.05)).toBeGreaterThanOrEqual(4.5); } });
it("never puts one colour beside itself and stays the same between visits", () => { const c = cloths(63).map((x) => JSON.stringify(x)); c.forEach((x, i) => { expect(x).not.toBe(c[i + 1]); expect(x).not.toBe(c[i + 2]); }); expect(new Set(c).size).toBe(CLOTHS.length); expect(cloths(63)).toEqual(cloths(63)); });
