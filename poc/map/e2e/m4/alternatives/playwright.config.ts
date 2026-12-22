import { defineConfig } from '@playwright/test';
export default defineConfig({testDir:'.',testMatch:'replay.spec.ts',use:{baseURL:'http://127.0.0.1:49563',channel:'chrome'}});
