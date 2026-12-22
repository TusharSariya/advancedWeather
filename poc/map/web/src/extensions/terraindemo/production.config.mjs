import { defineConfig } from "@playwright/test";
export default defineConfig({
  testDir: ".",
  testMatch: "production.spec.js",
  use: {
    baseURL: "http://127.0.0.1:49284",
    channel: "chrome",
    launchOptions: { args: ["--enable-unsafe-swiftshader"] },
  },
  webServer: {
    command:
      "poc/map/server/.venv/bin/python -m uvicorn poc.map.server.app:create_app --factory --host 127.0.0.1 --port 49284",
    cwd: "../../../../../..",
    url: "http://127.0.0.1:49284",
  },
});
