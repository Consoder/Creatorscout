/** Where each number stands at moment t (0 to 1) when they count up one after another, overlapping a little. Ends on the exact values. */
export function counted(goals: number[], t: number) {
  const each = 1 / (1 + (goals.length - 1) * 0.55);
  return goals.map((g, i) => { const p = Math.min(1, Math.max(0, (t - i * each * 0.55) / each)); return t >= 1 ? g : g * (1 - (1 - p) ** 3); });
}
