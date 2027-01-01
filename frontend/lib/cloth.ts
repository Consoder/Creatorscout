const INK = "#0b2152", WHITE = "#ffffff";
/** Bindings chosen to sit together on the blue, each with lettering that reads on it. */
export const CLOTHS = [["#cf4636", WHITE], ["#f0b73a", INK], ["#1f7f68", WHITE], ["#f6ead0", INK], ["#8fb8ff", INK], ["#8f3d5f", WHITE], ["#f08a4b", INK]] as const;
/** Looks shuffled, is the same on every visit, and never repeats a colour within three books. */
export function cloths(n: number, seed = 11) {
  const out: number[] = []; let s = seed;
  for (let i = 0; i < n; i++) { const left = CLOTHS.map((_, k) => k).filter((k) => !out.slice(-2).includes(k)); s = (s * 48271) % 2147483647; out.push(left[s % left.length]); }
  return out.map((k) => ({ "--cloth": CLOTHS[k][0], "--letter": CLOTHS[k][1] }) as React.CSSProperties);
}
