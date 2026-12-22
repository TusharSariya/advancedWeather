import { defineConfig } from '../../../web/node_modules/@playwright/test/index.mjs';
import {mkdtempSync} from 'node:fs';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
export default defineConfig({testDir:'.',globalSetup:'./setup.ts',testMatch:/demo.walk.ts/,workers:1,timeout:120000,outputDir:mkdtempSync(join(tmpdir(),'m3-demo-results-')),use:{baseURL:'http://127.0.0.1:49373',channel:'chrome',launchOptions:{args:['--enable-unsafe-swiftshader']}}});
