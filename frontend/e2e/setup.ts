import { test as setup } from "@playwright/test";
for (const role of ["manager", "viewer"]) {
  setup(`sign in as ${role}`, async ({ page }) => {
    await page.goto("/login");
    await page.waitForLoadState("networkidle");
    await page.getByText("I have my own account").click();
    await page.getByLabel("Email").fill(`${role}@example.com`);
    await page.getByLabel("Password").fill("e2e-password-123");
    await page.getByRole("button", { name: "Sign in" }).click();
    await page.getByRole("heading", { level: 1, name: role === "viewer" ? "Open a book. Look inside." : "Are these letters good?" }).waitFor();
    await page.context().storageState({ path: `test-results/.auth/${role}.json` });
  });
}
