import config from './playwright.config';
export default { ...config, testMatch: "production.spec.ts", webServer: undefined, use: { ...config.use, baseURL: 'http://127.0.0.1:8000' } };
