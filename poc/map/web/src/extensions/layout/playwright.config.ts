import { defineConfig } from '@playwright/test';
export default defineConfig({ testDir: '.', testMatch: 'layout.spec.ts', use: { baseURL: 'http://127.0.0.1:49267', channel: 'chrome', launchOptions: { args: ['--enable-unsafe-swiftshader'] } }, webServer: { cwd: new URL('../../..', import.meta.url).pathname, command: 'npm run dev -- --port 49267', url: 'http://127.0.0.1:49267' } });
