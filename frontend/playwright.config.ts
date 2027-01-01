import { defineConfig } from "@playwright/test";

const python = process.env.PYTHON ?? (process.platform === "win32" ? "../backend/.venv/Scripts/python" : "../backend/.venv/bin/python");
/** Own ports and own database, so a run never touches the development data. */
export default defineConfig({
  testDir: "e2e", timeout: 60_000, expect: { timeout: 15_000 }, workers: 2, fullyParallel: true, reporter: [["list"]],
  // The tour plays on a first visit. Only the tests about it start without this note.
  use: { baseURL: "http://127.0.0.1:3100", storageState: { cookies: [], origins: [{ origin: "http://127.0.0.1:3100", localStorage: [{ name: "creatorscout-tour", value: "closed" }] }] }, trace: "retain-on-failure" },
  projects: [{ name: "setup", testMatch: /setup\.ts/ }, { name: "chromium", testMatch: /\.spec\.ts/, dependencies: ["setup"] }],
  webServer: [
    { command: `"${python}" ../backend/tests/e2e_server.py`, url: "http://127.0.0.1:8100/api/health", timeout: 120_000 },
    { command: "npx next start -p 3100", url: "http://127.0.0.1:3100/login", timeout: 120_000, env: { NEXT_DIST: ".next-e2e" } },
  ],
});
