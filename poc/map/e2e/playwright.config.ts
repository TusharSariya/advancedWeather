import { mkdtempSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { defineConfig } from "../web/node_modules/@playwright/test/index.mjs";
export default defineConfig({
  testDir: ".",
  testMatch: "*.spec.ts",
  timeout: 45000,
  workers: 1,
  outputDir: mkdtempSync(join(tmpdir(), "weather-map-e2e-")),
  use: {
    baseURL: "http://127.0.0.1:48320",
    channel: "chrome",
    launchOptions: { args: ["--enable-unsafe-swiftshader"] },
  },
  webServer: {
    command: "python3 poc/map/run.py --port 48320",
    cwd: "../../..",
    url: "http://127.0.0.1:48320",
    timeout: 60000,
  },
});
