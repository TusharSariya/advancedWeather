import config from './playwright.config';
export default { ...config, testDir: '../../../tests', testMatch: 'shell.spec.ts' };
