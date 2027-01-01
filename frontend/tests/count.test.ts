import { expect, it } from "vitest";
import { counted } from "@/lib/count";
import { EXAMPLE } from "@/lib/landing";

const goals = EXAMPLE.rows.map((r) => r.points), sum = (n: number[]) => n.reduce((a, b) => a + b, 0);
it("counts from zero to exactly the score, never backwards", () => {
  expect(counted(goals, 0)).toEqual(goals.map(() => 0)); expect(counted(goals, 1)).toEqual(goals); expect(sum(goals)).toBeCloseTo(EXAMPLE.total, 5);
  for (let t = 0; t < 1; t += 0.05) { expect(sum(counted(goals, t + 0.05))).toBeGreaterThanOrEqual(sum(counted(goals, t))); expect(sum(counted(goals, t))).toBeLessThanOrEqual(EXAMPLE.total); }
});
