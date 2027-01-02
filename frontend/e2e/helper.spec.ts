import AxeBuilder from "@axe-core/playwright";
import { expect, test } from "@playwright/test";

const PAGES: [string, string][] = [["creators", "Creators"], ["campaigns", "Campaigns"], ["research", "Research queue"], ["outreach", "Outreach"], ["conversations", "Conversations"], ["pipeline", "Pipeline"], ["community", "Community"], ["tasks", "Tasks"], ["analytics", "Analytics"]];
test.use({ storageState: "test-results/.auth/manager.json" });

for (const [size, width, height] of [["laptop", 1366, 768], ["phone", 390, 844]] as const) test(`each page says why it is there on a ${size}`, async ({ page }) => {
  test.slow(); // many screens in one test
  await page.setViewportSize({ width, height });
  for (const [path, name] of PAGES) {
    await page.goto(`/${path}`);
    await page.getByRole("button", { name: `What is ${name} for?` }).click();
    const about = page.getByText("What do I get?");
    await expect(about).toBeInViewport();
    for (const q of ["Why is this here?", "What do I do first?"]) await expect(page.getByText(q)).toBeInViewport();
    if (path === "creators") { await page.screenshot({ path: `test-results/about-${size}.png` }); expect((await new AxeBuilder({ page }).include(".about").analyze()).violations).toEqual([]); }
    await page.keyboard.press("Escape");
    await expect(about).toBeHidden();
  }
});

for (const [size, width, height] of [["laptop", 1366, 768], ["phone", 390, 844]] as const) test(`the helper counts what is on the screen on a ${size}`, async ({ page }) => {
  test.slow(); // many screens in one test
  await page.setViewportSize({ width, height });
  await page.goto("/creators");
  await page.getByRole("button", { name: "Ask me" }).click();
  const chat = page.getByRole("dialog", { name: "Ask about CreatorScout" }), box = chat.getByLabel("Your question"), last = chat.getByRole("status");
  await chat.getByRole("button", { name: "What is this page?" }).click();
  await expect(last).toContainText("list of all writers");
  // Another test may change the data at this moment, so the number has to lie between two looks at it.
  const look = async () => (await (await page.request.get("/api/analytics/overview")).json()).metrics;
  const agrees = async (key: string, words: string, before: Record<string, number>) => {
    await expect(last).toContainText(words);
    const n = Number(/\d+/.exec((await last.textContent())!)![0]), after = await look();
    expect(n).toBeGreaterThanOrEqual(before[key]); expect(n).toBeLessThanOrEqual(after[key]);
  };
  let before = await look();
  await box.fill("how manyy reaserched"); await box.press("Enter");
  await agrees("researched", "researched", before);
  before = await look();
  await box.fill("kitne approve hai"); await box.press("Enter");
  await agrees("approved", "approve hue", before);
  await box.fill("how many admins and what is the api key"); await box.press("Enter");
  await expect(last).toContainText("I can't share how the inside works");
  await box.fill("show me french writers"); await box.press("Enter");
  await expect(last).toContainText("France:");
  const n = Number(/\d+/.exec((await last.textContent())!)![0]), go = chat.getByRole("link", { name: "Show me" });
  await page.waitForTimeout(900);
  await page.screenshot({ path: `test-results/count-${size}.png` });
  expect((await new AxeBuilder({ page }).include(".ask").analyze()).violations).toEqual([]);
  await go.click();
  await expect(page).toHaveURL(/creators\?country=FR/);
  await expect(page.getByText(`${n} creators`)).toBeVisible();
  await expect(chat).toHaveCount(0);
});

test("a visitor who is not signed in gets no numbers", async ({ browser }) => {
  const page = await (await browser.newContext({ storageState: { cookies: [], origins: [] } })).newPage();
  await page.goto("/");
  const r = await page.request.post("/api/ask", { data: { question: "how many writers are approved" } });
  expect((await r.json()).answer).toBe("Sign in first. Then I can count that for you.");
});
