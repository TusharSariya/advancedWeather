import { test, expect } from '../../../web/node_modules/@playwright/test/index.mjs';
test('actual retained comparison and missing replay', async ({page}) => {
  await page.route('**/*', r => new URL(r.request().url()).hostname==='127.0.0.1' ? r.continue() : r.abort());
  await page.goto('/?offline=1');
  await page.getByLabel('Explorer panel').selectOption('m4-alternatives');
  await page.getByRole('button',{name:'Read retained local IFS capture'}).click();
  await expect(page.getByText(/retained-capture/)).toContainText('67.725%');
  await expect(page.getByText(/retained-capture/)).toContainText('95.500%');
  await expect(page.getByText(/retained-capture/)).toContainText('release unknown');
  await page.route('**/api/extensions/v1/m4_alternatives/replay', r=>r.fulfill({json:{status:'missing',points:[]}}));
  await page.getByRole('button',{name:'Read retained local IFS capture'}).click();
  await expect(page.getByText(/missing\. /)).toBeVisible();
  await expect(page.getByText(/67.725%/)).toHaveCount(0);
});
