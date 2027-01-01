import AxeBuilder from "@axe-core/playwright";
import { expect, test } from "@playwright/test";
import { paintCovers } from "./covers";

test.beforeEach(paintCovers);

test.use({ storageState: "test-results/.auth/manager.json" });
for (const path of ["/", "/login", "/overview", "/find", "/choose", "/letters", "/replies", "/campaigns", "/campaigns/1", "/creators", "/creators/1", "/research", "/outreach", "/pipeline", "/conversations", "/community", "/tasks", "/analytics", "/settings"]) {
  test(`${path} loads cleanly, fits a phone and is accessible`, async ({ page }) => {
    const errors: string[] = [];
    page.on("console", (m) => { if (m.type() === "error") errors.push(m.text()); });
    page.on("pageerror", (e) => errors.push(e.message));
    await page.goto(path);
    await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
    await expect(page.getByLabel("Loading")).toHaveCount(0);
    const { violations } = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa"]).exclude("nextjs-portal").analyze();
    expect(violations.map((v) => `${v.id}: ${v.nodes.slice(0, 3).map((n) => n.html.slice(0, 160)).join(" | ")}`)).toEqual([]);
    await page.setViewportSize({ width: 390, height: 844 });
    expect(await page.evaluate(() => document.documentElement.scrollWidth - innerWidth)).toBeLessThanOrEqual(0);
    expect(errors).toEqual([]);
  });
}
