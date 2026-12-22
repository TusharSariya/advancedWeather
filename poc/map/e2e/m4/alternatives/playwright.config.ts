import { defineConfig } from '../../../web/node_modules/@playwright/test/index.mjs';
export default defineConfig({testDir:'.',testMatch:'replay.spec.ts',use:{baseURL:'http://127.0.0.1:49563',channel:'chrome'}});
