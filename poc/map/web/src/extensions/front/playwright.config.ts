import { defineConfig } from "@playwright/test";
export default defineConfig({
  testDir: ".",
  testMatch: "*.spec.ts",
  workers: 1,
  use: {
    baseURL: "http://127.0.0.1:49297",
    channel: "chrome",
    launchOptions: { args: ["--enable-unsafe-swiftshader"] },
  },
  webServer: [
    {
      command: "python3 poc/map/run.py --port 50297",
      cwd: "../../../../../..",
      url: "http://127.0.0.1:50297",
      timeout: 60000,
    },
    {
      command: "npm run dev -- --config src/extensions/front/vite.config.ts",
      url: "http://127.0.0.1:49297",
      timeout: 60000,
    },
  ],
});
