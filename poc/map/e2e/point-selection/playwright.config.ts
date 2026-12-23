import {mkdtempSync} from 'node:fs';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import {defineConfig} from '../../web/node_modules/@playwright/test/index.mjs';

const baseURL = new URL(process.env.AVALON_REPLAY_URL ?? 'http://127.0.0.1:48980');
if (baseURL.protocol !== 'http:' || baseURL.hostname !== '127.0.0.1') {
  throw Error('Avalon verification requires a loopback server');
}
export default defineConfig({
  testDir: '..',
  testMatch: ['point-selection/retained.replay.ts', 'overlay/*.spec.ts'],
  timeout: 180_000,
  expect: {timeout: 90_000},
  workers: 1,
  outputDir: mkdtempSync(join(tmpdir(), 'avalon-point-replay-')),
  use: {
    baseURL: baseURL.origin,
    channel: 'chrome',
    launchOptions: {args: ['--enable-unsafe-swiftshader', '--disable-background-networking']},
    serviceWorkers: 'block',
    reducedMotion: 'reduce',
  },
});
