import { defineConfig } from '@playwright/test';
export default defineConfig({ testDir: '.', testMatch: 'browser.spec.js', use: { baseURL: 'http://127.0.0.1:50276', channel: 'chrome', launchOptions: { args: ['--enable-unsafe-swiftshader'] } }, webServer: { command: 'npm --prefix ../../.. run dev -- --port 50276 --strictPort', url: 'http://127.0.0.1:50276' } });
