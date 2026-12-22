import { defineConfig } from '@playwright/test';
export default defineConfig({ testDir: '.', testMatch: 'browser.spec.ts', use: { baseURL: 'http://127.0.0.1:49278', channel: 'chrome' }, webServer: { command: 'npm run dev -- --port 49278', url: 'http://127.0.0.1:49278', reuseExistingServer: false } });
