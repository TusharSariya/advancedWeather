import { defineConfig } from '@playwright/test';
export default defineConfig({
  testDir: '.', testMatch: 'evidence.spec.ts',
  use: { baseURL: 'http://127.0.0.1:49286', channel: 'chrome', launchOptions: { args: ['--enable-unsafe-swiftshader'] } },
  webServer: { command: 'npm run dev -- --port 49286', cwd: new URL('../../..', import.meta.url).pathname, url: 'http://127.0.0.1:49286', reuseExistingServer: false },
});
