import { defineConfig } from "@playwright/test";
export default defineConfig({
  testDir: ".",
  testMatch: "cloud.spec.ts",
  use: { baseURL: "http://127.0.0.1:5191", channel: "chrome" },
  webServer: {
    command: "npm run dev -- --port 5191",
    url: "http://127.0.0.1:5191",
  },
});
