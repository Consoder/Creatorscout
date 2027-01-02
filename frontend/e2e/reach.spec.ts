import { expect, test } from "@playwright/test";
import { paintCovers } from "./covers";

test.beforeEach(paintCovers);

/** On a small laptop the work is on screen when the page opens. */
test.use({ storageState: "test-results/.auth/manager.json", viewport: { width: 1366, height: 768 } });
const scrolls = () => document.documentElement.scrollHeight - innerHeight;

for (const [path, main] of [["/overview", ".jobs a >> nth=3"], ["/find", ".pick-story .big >> nth=-1"], ["/choose", ".writer .big >> nth=-1"], ["/letters", ".letter .big >> nth=-1"], ["/replies", ".reply .big >> nth=-1"]]) {
  test(`${path} is one screen with its button in sight`, async ({ page }) => {
    await page.goto(path);
    await expect(page.locator(main)).toBeInViewport({ ratio: 1 });
    expect(await page.evaluate(scrolls)).toBeLessThanOrEqual(0);
  });
}
test("every job has a way back to the main site, which keeps you signed in", async ({ page }) => {
  for (const path of ["/overview", "/find", "/choose", "/letters", "/replies"]) { await page.goto(path); await expect(page.getByRole("link", { name: "Main site" })).toBeInViewport({ ratio: 1 }); }
  await page.getByRole("link", { name: "Main site" }).click();
  await expect(page.getByRole("heading", { level: 1, name: /Read the author/ })).toBeVisible();
  await page.getByRole("button", { name: "Open the demo" }).first().click();
  await expect(page.getByText("Signed in as manager")).toBeVisible();
});
test("the score counts up from nothing to its total", async ({ page }) => {
  await page.goto("/");
  const total = page.locator(".score-total"), bar = page.locator(".meter i").last();
  await expect(total).toHaveText("0.0");
  await page.locator("#score").evaluate((e) => scrollTo({ top: (e as HTMLElement).offsetTop, behavior: "instant" }));
  await expect.poll(async () => { const n = Number(await total.textContent()); return n > 0 && n < 79; }, { intervals: [30] }).toBe(true);
  await expect(total).toHaveText("79.3");
  await expect(bar).toHaveAttribute("style", /width: 83/);
});
test("the menu shows Home and four jobs until More is opened", async ({ page }) => {
  await page.goto("/overview");
  const menu = page.getByRole("navigation", { name: "Side navigation" });
  for (const name of ["Home", "Find", "Choose", "Send", "Read"]) await expect(menu.getByRole("link", { name, exact: true })).toBeVisible();
  await expect(menu.getByRole("link", { name: "Pipeline" })).toBeHidden();
  await menu.getByRole("button", { name: "More" }).first().click();
  await menu.getByRole("link", { name: "Pipeline" }).click();
  await expect(page).toHaveURL(/pipeline/);
});
test("a cover that will not load becomes a plain binding", async ({ page }) => {
  await page.route("https://covers.openlibrary.org/**", (r) => r.abort());
  await page.goto("/choose");
  await expect(page.locator(".writer .cover")).toBeVisible(); await expect(page.locator(".writer img")).toHaveCount(0);
});
for (const [width, height] of [[1366, 768], [1366, 625], [1280, 640], [1920, 1080], [2560, 1080], [390, 844]]) {
  test(`landing books stand whole on a ${width} by ${height} screen`, async ({ page }) => {
    await page.setViewportSize({ width, height });
    await page.goto("/");
    await expect(page.locator(".hero .book").first()).toBeVisible();
    await page.waitForTimeout(2500); // the opening wave
    const box = (await page.locator(".hero .shelf svg").boundingBox())!;
    expect(box.y + box.height).toBeLessThanOrEqual(height + 1);
    expect(box.height).toBeGreaterThanOrEqual(150);
    const last = (await page.locator(".hero .book").last().locator("rect").boundingBox())!;
    expect(last.x + last.width).toBeLessThanOrEqual(width); expect(last.x + last.width).toBeGreaterThanOrEqual(width - 24); // no empty space where a book should be
    const act = (await page.locator(".hero-act").boundingBox())!, caption = (await page.locator(".hero .shelf-caption").boundingBox())!;
    expect(act.y + act.height).toBeLessThanOrEqual(caption.y);
    expect(caption.y + caption.height).toBeLessThanOrEqual(box.y + 1);
  });
  test(`the closing screen fits a ${width} by ${height} screen whole`, async ({ page }) => {
    await page.setViewportSize({ width, height });
    await page.goto("/");
    await page.evaluate(() => document.fonts.ready);
    await page.evaluate(() => scrollTo({ top: document.documentElement.scrollHeight, behavior: "instant" }));
    await page.waitForTimeout(400);
    const end = (await page.locator(".finale").boundingBox())!;
    expect(Math.abs(end.y)).toBeLessThanOrEqual(1);
    expect(Math.abs(end.height - height)).toBeLessThanOrEqual(1);
    for (const part of [page.locator(".close h2"), page.locator(".close button"), page.locator(".finale .domino:visible").first(), page.locator(".finale .domino:visible").last()]) await expect(part).toBeInViewport({ ratio: 0.995 }); // the book row can end a fraction of a pixel low
    const row = page.locator(".finale .domino:visible").first().locator(".binding"), left = (await row.first().boundingBox())!, right = (await row.last().boundingBox())!;
    expect(left.x).toBeLessThanOrEqual(width * 0.03); expect(right.x + right.width).toBeGreaterThanOrEqual(width * 0.97); // edge to edge
    expect(await page.evaluate(() => document.documentElement.scrollWidth - innerWidth)).toBeLessThanOrEqual(0);
  });
}
test("the second page explains everything on one laptop screen", async ({ page }) => {
  await page.goto("/");
  const why = page.locator(".why");
  await page.getByRole("link", { name: "What is this?" }).click();
  await expect.poll(async () => Math.abs((await why.boundingBox())!.y)).toBeLessThanOrEqual(1);
  for (const name of ["The problem", "What I made", "Who it helps", "How to use it", "Find", "Read"]) await expect(why.getByRole("heading", { name, exact: true })).toBeInViewport({ ratio: 1 });
  expect((await why.boundingBox())!.height).toBeLessThanOrEqual(769);
  expect(await page.evaluate(() => [...document.querySelectorAll("main > section")].map((s) => s.className))).toEqual(["hero", "why", "path", "score"]);
});
test("the next landing section wipes over a still one, and nothing is held without motion", async ({ page }) => {
  /** Where the section being left sits on screen at the start and the middle of the wipe. */
  const drift = (from: string, to: string) => page.evaluate(async ([a, b]) => {
    const old = document.querySelector<HTMLElement>(a)!, next = document.querySelector<HTMLElement>(b)!, at: number[] = [];
    for (const share of [0.85, 0.3]) { scrollTo({ top: next.offsetTop - innerHeight * share, behavior: "instant" }); await new Promise((r) => setTimeout(r, 250)); at.push(old.getBoundingClientRect().bottom); }
    return Math.round(at[0] - at[1]);
  }, [from, to]);
  await page.goto("/");
  for (const [from, to] of [[".hero", ".why"], [".why", ".path"], [".path", ".score"], [".score", ".finale"]]) expect(Math.abs(await drift(from, to))).toBeLessThanOrEqual(2);
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.reload();
  expect(await drift(".path", ".score")).toBeGreaterThan(300);
});
for (const [path, button] of [["/conversations", "Record reply"], ["/community", "Resolve"], ["/research", "Qualify"]]) {
  test(`${path} shows its main action without scrolling`, async ({ page }) => {
    await page.goto(path);
    // The newest thread may belong to someone who opted out, and those take no replies.
    if (path === "/conversations") await page.getByRole("button", { name: /Ximena Arcoverde/ }).click();
    await expect(page.getByRole("button", { name: button }).first()).toBeInViewport({ ratio: 1 });
  });
}

test("only the page's own scripts run, and each visit gets a new word for them", async ({ page }) => {
  const words: string[] = [], blocked: string[] = [];
  page.on("console", (m) => { if (m.type() === "error") blocked.push(m.text()); });
  for (const path of ["/", "/login", "/login"]) {
    const csp = (await page.goto(path))!.headers()["content-security-policy"];
    const scripts = csp.split("; ").find((x) => x.startsWith("script-src"))!;
    expect(scripts).not.toContain("unsafe");
    words.push(/'nonce-([^']+)'/.exec(scripts)![1]);
  }
  expect(new Set(words).size).toBe(3);
  await expect(page.getByRole("button", { name: /Enter as|Sign in/ }).first()).toBeVisible(); // the page itself works
  expect(blocked.filter((x) => /Content Security Policy/i.test(x))).toEqual([]);
  // What an attacker would manage to slip in: a script tag and an event handler.
  await page.evaluate(() => { document.body.insertAdjacentHTML("beforeend", '<img src="data:," onerror="window.hacked = 1">'); const s = document.createElement("div"); s.innerHTML = '<a id="bad" href="#" onclick="window.hacked = 1">x</a>'; document.body.append(s); document.getElementById("bad")!.click(); });
  await expect.poll(() => blocked.some((x) => /Content Security Policy/i.test(x))).toBe(true);
  expect(await page.evaluate(() => (window as unknown as { hacked?: number }).hacked)).toBeUndefined();
});
