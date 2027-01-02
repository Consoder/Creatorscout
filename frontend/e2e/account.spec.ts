import AxeBuilder from "@axe-core/playwright";
import { createHmac } from "node:crypto";
import { expect, type Page, test } from "@playwright/test";
import { paintCovers } from "./covers";

test.beforeEach(paintCovers);
const A = "ABCDEFGHIJKLMNOPQRSTUVWXYZ234567";
/** What an authenticator app shows, `ahead` steps from now. */
function code(key: string, ahead = 0) {
  const bits = [...key].map((c) => A.indexOf(c).toString(2).padStart(5, "0")).join(""), secret = Buffer.from(bits.match(/.{8}/g)!.map((b) => parseInt(b, 2))), step = Buffer.alloc(8);
  step.writeBigUInt64BE(BigInt(Math.floor(Date.now() / 30000) + ahead));
  const h = createHmac("sha1", secret).update(step).digest(), at = h[19] & 15;
  return String((h.readUInt32BE(at) & 0x7fffffff) % 1e6).padStart(6, "0");
}
async function signIn(page: Page, email: string, password: string) {
  await page.goto("/login"); await page.waitForLoadState("networkidle");
  await page.getByText("I have my own account").click();
  await page.getByLabel("Email").fill(email); await page.getByLabel("Password", { exact: true }).fill(password);
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
}
const clean = async (page: Page) => expect((await new AxeBuilder({ page }).analyze()).violations.map((v) => `${v.id}: ${v.nodes[0].html}`)).toEqual([]);

test("a person locks the account with a phone, loses the password, and gets back in", async ({ page, browser }) => {
  test.slow();
  const email = `new${Date.now()}@example.com`, admin = await (await browser.newContext({ baseURL: "http://127.0.0.1:3100", storageState: { cookies: [], origins: [] } })).request;
  expect((await admin.post("/api/auth/login", { data: { email: "admin@example.com", password: "e2e-password-123" } })).status()).toBe(200);
  const made = await admin.post("/api/users", { data: { email, name: "Nora Neu", role: "member", password: "first-password-1" } });
  expect(made.status()).toBe(201);

  await signIn(page, email, "first-password-1");
  await page.waitForURL(/overview/);
  await page.goto("/settings?tab=account");
  await expect(page.getByText("This one")).toBeVisible();
  await page.getByLabel("Your password").fill("first-password-1");
  await page.getByRole("button", { name: "Set up" }).click();
  const key = (await page.locator(".key").textContent())!.replace(/ /g, "");
  await expect(page.locator(".qr")).toBeVisible();
  expect(await page.locator(".qr").evaluate((i: HTMLImageElement) => i.naturalWidth)).toBeGreaterThan(50);
  await page.getByLabel("Code from your phone").fill(code(key));
  await page.getByRole("button", { name: "Turn on" }).click();
  await expect(page.locator(".spare")).toContainText("-");
  await clean(page);
  await page.getByRole("button", { name: "I saved them" }).click();
  await expect(page.getByRole("button", { name: "Turn off" })).toBeVisible();

  const { link } = await (await admin.post(`/api/users/${(await made.json()).id}/reset-link`)).json();
  const other = await (await browser.newContext({ baseURL: "http://127.0.0.1:3100", storageState: { cookies: [], origins: [] } })).newPage();
  await other.goto(`/reset#${link.split("#")[1]}`);
  await expect(other).toHaveURL(/\/reset$/); // the secret word is gone from the address
  await other.getByLabel("New password").fill("second-password-2"); await clean(other);
  await other.getByRole("button", { name: "Save" }).click();
  await expect(other.getByText("Your new password works now")).toBeVisible();
  expect((await page.request.get("/api/auth/me")).status()).toBe(401); // signed out everywhere

  await signIn(other, email, "second-password-2");
  await other.getByLabel("Code from your phone").fill("000000");
  await other.getByRole("button", { name: "Sign in", exact: true }).click();
  await expect(other.getByText("That code is not right")).toBeVisible();
  await other.getByLabel("Code from your phone").fill(code(key, 1));
  await other.getByRole("button", { name: "Sign in", exact: true }).click();
  await other.waitForURL(/overview/);
});

test("forgetting a password looks the same for everyone", async ({ page }) => {
  await page.goto("/login"); await page.waitForLoadState("networkidle");
  await page.getByText("I have my own account").click();
  await page.getByRole("link", { name: "I forgot my password" }).click();
  await expect(page.getByRole("heading", { name: "Forgot your password?" })).toBeVisible();
  await page.getByLabel("Email").fill("nobody@example.com"); await clean(page);
  await page.getByRole("button", { name: "Send me a link" }).click();
  await expect(page.getByText("Look in your email")).toBeVisible();
  await page.goto("/reset"); await expect(page.getByText("This link is not complete")).toBeVisible();
});

test("the open demo has no password to change", async ({ page }) => {
  expect((await page.request.post("/api/auth/demo?role=member")).status()).toBe(200);
  await page.goto("/settings?tab=account");
  await expect(page.getByText("This is the open demo")).toBeVisible();
  await expect(page.getByLabel("New password")).toHaveCount(0); await clean(page);
});

test.describe("manager", () => {
  test.use({ storageState: "test-results/.auth/manager.json" });
  test("settings show what is stuck and whether the score works", async ({ page }) => {
    await page.goto("/settings?tab=integrations");
    await expect(page.getByText("Is anything stuck?")).toBeVisible(); await clean(page);
    await page.getByRole("tab", { name: "Scoring" }).or(page.getByRole("button", { name: "Scoring" })).first().click();
    await expect(page.getByText("Does the score work?")).toBeVisible(); await clean(page);
  });
  test("a finished task leaves the list at once, and comes back if the server says no", async ({ page }) => {
    await page.goto("/tasks"); await page.getByRole("button", { name: "Everyone's" }).click();
    const rows = page.getByRole("button", { name: "Mark done" });
    await expect(rows.first()).toBeVisible();
    await page.waitForLoadState("networkidle");
    const n = await rows.count();
    let answer = () => {};
    await page.route("**/api/tasks/*", async (r) => { await new Promise<void>((ok) => { answer = ok; }); await r.fulfill({ status: 503, contentType: "application/json", body: '{"detail":"Busy"}' }); });
    await rows.first().click();
    await expect(rows).toHaveCount(n - 1); // the server has not answered yet
    answer();
    await expect(rows).toHaveCount(n); await expect(page.getByRole("alert").filter({ hasText: "Busy" })).toBeVisible();
  });
  test("a profile says how sure each fact is", async ({ page }) => {
    await page.goto("/creators/1"); await expect(page.getByText("How sure are we?")).toBeVisible(); await expect(page.locator(".sure")).toHaveCount(5); await clean(page);
  });
  test("a letter that may have gone out is asked about, never sent again by itself", async ({ page }) => {
    const [d] = await (await page.request.get("/api/drafts?limit=1")).json(), asked: unknown[] = [];
    await page.route("**/api/outreach/status", (r) => r.fulfill({ json: { mode: "resend", daily_limit: 20, sent_today: 3 } }));
    await page.route(/\/api\/drafts\?status=/, (r) => { const status = new URL(r.request().url()).searchParams.get("status"), ours = status === "unsure" || status === "approved"; return r.fulfill({ headers: { "x-total-count": ours ? "1" : "0" }, json: ours ? [{ ...d, status, creator: { ...d.creator, contact_status: null } }] : [] }); });
    await page.route("**/api/drafts/*/settle", (r) => { asked.push(r.request().postDataJSON()); return r.fulfill({ json: d }); });
    await page.goto("/outreach");
    await expect(page.getByText("3 of 20 emails sent today.")).toBeVisible(); // real email is never called simulated
    await page.getByRole("button", { name: "To check" }).click();
    await expect(page.getByText("Did this letter arrive?")).toBeVisible(); await clean(page);
    await expect(page.getByRole("button", { name: /^Send/ })).toHaveCount(0);
    await page.getByRole("button", { name: "Yes, it went out" }).click();
    await expect.poll(() => asked).toEqual([{ arrived: true }]);
    await page.getByRole("button", { name: "Approved", exact: true }).click();
    await expect(page.getByText("Check the address first")).toBeVisible();
    await expect(page.getByRole("button", { name: "Send email" })).toBeDisabled();
  });
  for (const [size, width, height] of [["laptop", 1366, 768], ["phone", 390, 844]] as const) test(`pages do not jump while they load on a ${size}`, async ({ page }) => {
    test.slow();
    await page.setViewportSize({ width, height });
    await page.addInitScript(() => { const w = window as unknown as { moved: number }; w.moved = 0; new PerformanceObserver((l) => { for (const e of l.getEntries() as unknown as { value: number; hadRecentInput: boolean }[]) if (!e.hadRecentInput) w.moved += e.value; }).observe({ type: "layout-shift", buffered: true }); });
    const moved: Record<string, number> = {};
    for (const p of ["/", "/login", "/overview", "/find", "/choose", "/letters", "/replies", "/creators", "/creators/1", "/tasks", "/analytics", "/outreach"]) { await page.goto(p); await page.waitForLoadState("networkidle"); await page.waitForTimeout(600); moved[p] = Math.round(1000 * await page.evaluate(() => (window as unknown as { moved: number }).moved)) / 1000; }
    console.log(size, JSON.stringify(moved));
    expect(Object.entries(moved).filter(([, v]) => v > 0.1)).toEqual([]); // what Google calls good
  });
});
