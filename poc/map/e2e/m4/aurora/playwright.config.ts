import {defineConfig} from '../../../web/node_modules/@playwright/test/index.mjs';
export default defineConfig({outputDir:'/tmp/m4-aurora-playwright-results',testDir:'.',testMatch:'*.spec.ts',workers:1,use:{headless:true,channel:'chrome',baseURL:'http://127.0.0.1:49567'},webServer:{command:'npm run dev --prefix poc/map/web -- --port 49567',url:'http://127.0.0.1:49567',cwd:'../../../../..'}});
