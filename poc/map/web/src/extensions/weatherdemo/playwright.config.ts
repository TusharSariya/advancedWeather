import { defineConfig } from "@playwright/test";
export default defineConfig({
  testDir: ".",
  testMatch: "*.spec.ts",
  workers: 1,
  use: {
    baseURL: "http://127.0.0.1:49274",
    channel: "chrome",
    launchOptions: { args: ["--enable-unsafe-swiftshader"] },
  },
  webServer: {
    command: "python3 poc/map/run.py --port 49274",
    cwd: "../../../../../..",
    url: "http://127.0.0.1:49274",
    timeout: 60000,
  },
});
