// The API address is fixed at build time, so browser tests need a build of their own.
import { execSync } from "node:child_process";
execSync("npx next build", { stdio: "inherit", env: { ...process.env, NEXT_DIST: ".next-e2e", API_URL: "http://127.0.0.1:8100" } });
