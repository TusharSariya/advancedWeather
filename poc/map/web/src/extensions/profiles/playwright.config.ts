import { defineConfig } from "@playwright/test";
export default defineConfig({
  testDir: ".",
  testMatch: "profiles.spec.ts",
  use: {
    baseURL: "http://127.0.0.1:49272",
    channel: "chrome",
    launchOptions: { args: ["--enable-unsafe-swiftshader"] },
  },
  webServer: {
    command:
      "poc/map/server/.venv/bin/python -m uvicorn poc.map.server.app:create_app --factory --host 127.0.0.1 --port 49272",
    cwd: new URL("../../../../../..", import.meta.url).pathname,
    url: "http://127.0.0.1:49272",
    reuseExistingServer: false,
  },
});
