import { defineConfig } from '@playwright/test';
export default defineConfig({ testDir: '.', testMatch: 'browser.spec.ts', workers: 1, use: { baseURL: 'http://127.0.0.1:49281', channel: 'chrome' }, webServer: { command: 'npm run dev -- --port 49281', cwd: '../../../', url: 'http://127.0.0.1:49281' } });
