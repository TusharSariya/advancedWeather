import { defineConfig } from '@playwright/test';
export default defineConfig({testDir:'.',testMatch:'browser.spec.ts',workers:1,use:{baseURL:'http://127.0.0.1:48377',channel:'chrome'},webServer:{command:'python3 poc/map/run.py --port 48377',cwd:'../../../../../..',url:'http://127.0.0.1:48377',timeout:60000}});
