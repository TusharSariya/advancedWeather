import { defineConfig } from '@playwright/test';
export default defineConfig({
  testDir: '.', testMatch: 'kit.spec.ts',
  use: { baseURL: 'http://127.0.0.1:49265', channel: 'chrome', launchOptions: { args: ['--enable-unsafe-swiftshader'] } },
  webServer: { command: 'npm run dev -- --port 49265', cwd: new URL('../../..', import.meta.url).pathname, url: 'http://127.0.0.1:49265', reuseExistingServer: false },
});
