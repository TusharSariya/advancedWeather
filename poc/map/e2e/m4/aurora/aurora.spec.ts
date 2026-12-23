import {test,expect} from '../../../web/node_modules/@playwright/test/index.mjs';
test('keyboard controls and explicit missing rows',async({page})=>{
 const external:string[]=[];
 await page.route('**/*',r=>{const u=new URL(r.request().url()); if(u.hostname!=='127.0.0.1' && u.hostname!=='localhost'){external.push(u.href);return r.abort();} return r.continue();});

 await page.route('**/api/extensions/v1/m4_aurora/evidence?**',r=>r.fulfill({json:{outcome:'Unknown',method:'visual',setup:'2026-12-23T02:40:00Z',rows:[23,24,25,26,27,28,29,46,47].map(row=>({row,name:'Source',status:'unavailable',reason:'No qualified sample'}))}}));
 await page.goto('/?offline=1');
 await page.getByLabel('Explorer panel').selectOption('m4-aurora');
 await page.getByRole('button',{name:'Read local evidence'}).focus();await page.keyboard.press('Enter');
 const summaries=page.locator('summary').filter({hasText:/^Row \d+ · Source · unavailable$/});
 await expect(summaries).toHaveCount(9);
 const secondRow=summaries.nth(1).locator('..');
 await expect(secondRow).not.toHaveAttribute('open','');
 await summaries.nth(1).focus();await page.keyboard.press('Enter');
 await expect(secondRow).toHaveAttribute('open','');
 await expect(secondRow.getByText(/No qualified sample/)).toBeVisible();
 expect(external).toEqual([]);
});
