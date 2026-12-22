import config from './playwright.config';
export default { ...config, testDir: '../../controls', testMatch: 'browser.spec.js' };
