import { test, expect } from '../../../web/node_modules/@playwright/test/index.mjs';
test('actual retained comparison and missing replay', async ({page}) => {
  await page.route('**/*', r => new URL(r.request().url()).hostname==='127.0.0.1' ? r.continue() : r.abort());
  await page.goto('/?offline=1');
  await page.getByLabel('Explorer panel').selectOption('m4-alternatives');
  await page.getByRole('button',{name:'Read retained local IFS capture'}).click();
  await expect(page.getByText('HRDPS 67.725%',{exact:true})).toBeVisible();
  await expect(page.getByText('HRDPS 95.500%',{exact:true})).toBeVisible();
  await page.getByText('Source and grid details',{exact:true}).click();
  await expect(page.getByText(/Provider release unknown/)).toBeVisible();
  await page.route('**/api/extensions/v1/m4_alternatives/replay', r=>r.fulfill({json:{status:'missing',points:[]}}));
  await page.getByRole('button',{name:'Read retained local IFS capture'}).click();
  await expect(page.getByText('Local IFS evidence unavailable. No replacement was fetched.')).toBeVisible();
  await expect(page.getByText('IFS unavailable',{exact:true})).toHaveCount(2);
  await expect(page.getByText(/IFS − HRDPS/)).toHaveCount(0);
});
