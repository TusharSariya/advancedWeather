import { defineConfig } from '@playwright/test';
export default defineConfig({ testDir: '.', testMatch: '*.spec.ts', use: { baseURL: 'http://127.0.0.1:49266', channel: 'chrome', launchOptions: { args: ['--enable-unsafe-swiftshader'] } }, webServer: { command: 'npm run dev -- --port 49266', cwd: '../../..', url: 'http://127.0.0.1:49266' } });
