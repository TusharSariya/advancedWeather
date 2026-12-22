declare const process: { env: Record<string, string | undefined> };
import { defineConfig } from '@playwright/test';
const port = process.env.PINS_TEST_PORT ?? '49285';
export default defineConfig({ testDir: '.', testMatch: '*.spec.ts', outputDir: '/tmp/weather-pins-results', workers: 1, use: { baseURL: `http://127.0.0.1:${port}`, channel: 'chrome', launchOptions: { args: ['--enable-unsafe-swiftshader'] } }, webServer: { command: `npm run build && npx vite preview --host 127.0.0.1 --port ${port}`, cwd: '../../..', url: `http://127.0.0.1:${port}` } });
