import { defineConfig } from '@playwright/test';
export default defineConfig({ testDir: '.', testMatch: 'obstacles.spec.ts', use: { baseURL: 'http://127.0.0.1:49283', channel: 'chrome' }, webServer: { command: 'poc/map/web/node_modules/.bin/vite preview poc/map/web --host 127.0.0.1 --port 49283', cwd: '../../../../../..', url: 'http://127.0.0.1:49283' } });
