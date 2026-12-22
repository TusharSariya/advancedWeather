import { defineConfig } from "@playwright/test";
export default defineConfig({
  testDir: ".",
  testMatch: "browser.spec.js",
  use: {
    baseURL: "http://127.0.0.1:5185",
    channel: "chrome",
    launchOptions: { args: ["--enable-unsafe-swiftshader"] },
  },
  webServer: {
    command: "npm run dev -- --port 5185",
    url: "http://127.0.0.1:5185",
  },
});
