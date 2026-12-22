import { defineConfig } from '@playwright/test';
export default defineConfig({
  testDir: '.', testMatch: 'wind.spec.ts', workers: 1,
  use: { baseURL: 'http://127.0.0.1:49271', channel: 'chrome', launchOptions: { args: ['--enable-unsafe-swiftshader'] } },
  webServer: { command: 'python3 poc/map/run.py --port 49271', cwd: new URL('../../../../../..',import.meta.url).pathname, url: 'http://127.0.0.1:49271', reuseExistingServer: false, timeout: 60000 },
});
