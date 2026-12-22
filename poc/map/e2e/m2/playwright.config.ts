import { defineConfig } from "../../web/node_modules/@playwright/test/index.mjs";
import { mkdtempSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
export default defineConfig({
  testDir: ".",
  timeout: 60000,
  workers: 1,
  outputDir: mkdtempSync(join(tmpdir(), "m2-walk-")),
  use: {
    channel: "chrome",
    launchOptions: { args: ["--enable-unsafe-swiftshader"] },
  },
  projects: [
    {
      name: "production",
      testMatch: /trip.walk.ts/,
      use: { baseURL: "http://127.0.0.1:8000" },
    },
    {
      name: "development",
      testMatch: /(lab|combined).walk.ts/,
      use: { baseURL: "http://127.0.0.1:49303" },
    },
  ],
  webServer: [
    {
      command: "python3 poc/map/run.py --port 8000",
      cwd: "../../../..",
      url: "http://127.0.0.1:8000",
      timeout: 120000,
    },
    {
      command: "npm run dev --prefix poc/map/web -- --port 49303 --strictPort",
      cwd: "../../../..",
      url: "http://127.0.0.1:49303",
      timeout: 60000,
    },
  ],
});
