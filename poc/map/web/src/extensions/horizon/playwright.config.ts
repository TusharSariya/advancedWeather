import { defineConfig } from '@playwright/test';
export default defineConfig({ testDir: '.', testMatch: 'horizon.spec.ts', use: { baseURL: 'http://127.0.0.1:49280', channel: 'chrome' }, webServer: { command: 'npm --prefix poc/map/web run dev -- --port 49280', cwd: '../../../../../..', url: 'http://127.0.0.1:49280' } });
