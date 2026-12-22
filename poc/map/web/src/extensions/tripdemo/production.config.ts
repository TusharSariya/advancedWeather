import { defineConfig } from "@playwright/test";
export default defineConfig({
  testDir: ".",
  testMatch: "production.spec.ts",
  use: {
    baseURL: "http://127.0.0.1:51295",
    channel: "chrome",
    launchOptions: { args: ["--enable-unsafe-swiftshader"] },
  },
  webServer: {
    command:
      "poc/map/server/.venv/bin/python -B -m poc.map.server.app --scene-dir poc/map/scene/output --port 51295",
    cwd: new URL("../../../../../..", import.meta.url).pathname,
    url: "http://127.0.0.1:51295",
    reuseExistingServer: false,
  },
});
