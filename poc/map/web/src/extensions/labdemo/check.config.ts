import { defineConfig } from "@playwright/test";
export default defineConfig({
  testDir: ".",
  testMatch: "check.spec.ts",
  use: {
    baseURL: "http://127.0.0.1:49300",
    channel: "chrome",
    launchOptions: { args: ["--enable-unsafe-swiftshader"] },
  },
  webServer: [
    {
      command: "npm run dev --prefix poc/map/web -- --port 49300",
      cwd: new URL("../../../../../..", import.meta.url).pathname,
      url: "http://127.0.0.1:49300",
    },
    {
      command:
        "poc/map/server/.venv/bin/python -B -m poc.map.server.app --scene-dir poc/map/scene/output --port 8000",
      cwd: new URL("../../../../../..", import.meta.url).pathname,
      url: "http://127.0.0.1:8000",
    },
  ],
});
