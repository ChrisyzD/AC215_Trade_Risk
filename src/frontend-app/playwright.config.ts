import { defineConfig } from "@playwright/test";

/** End-to-end checks against the running app (`make app` or `make live`): http://localhost:3000 unless E2E_URL is set.
 *  Uses the Chrome on this machine, so no browser download: `npm run e2e`. */
export default defineConfig({
  testDir: "e2e",
  timeout: 90_000,
  use: { baseURL: process.env.E2E_URL ?? "http://localhost:3000", channel: "chrome", viewport: { width: 1280, height: 900 } },
  reporter: "list",
});
