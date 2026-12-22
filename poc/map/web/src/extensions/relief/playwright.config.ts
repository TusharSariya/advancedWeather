import { defineConfig } from "@playwright/test";
export default defineConfig({
  testDir: ".",
  testMatch: "browser.spec.ts",
  workers: 1,
  use: { baseURL: "http://127.0.0.1:49282", channel: "chrome" },
  webServer: {
    command: "npm run dev -- --port 49282",
    cwd: "../../../",
    url: "http://127.0.0.1:49282",
  },
});
