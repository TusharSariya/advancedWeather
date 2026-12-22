import {test,expect} from '../../../web/node_modules/@playwright/test/index.mjs';
test('keyboard controls and explicit missing rows',async({page})=>{
 const external:string[]=[];
 await page.route('**/*',r=>{const u=new URL(r.request().url()); if(u.hostname!=='127.0.0.1' && u.hostname!=='localhost'){external.push(u.href);return r.abort();} return r.continue();});
 await page.goto('http://127.0.0.1:49567/?offline=1');
 await page.route('**/api/extensions/v1/m4_aurora/evidence?**',r=>r.fulfill({json:{outcome:'Unknown',method:'visual',setup:'2026-12-23T02:40:00Z',rows:[23,24,25,26,27,28,29,46,47].map(row=>({row,name:'Source',status:'unavailable',reason:'No qualified sample'}))}}));
 await page.evaluate(async()=>{const m=await import('/src/extensions/m4-aurora/index.ts'); document.body.replaceChildren();m.default.activate({panel(p:any){p.mount(document.body)},getSelection(){return {validUTC:'2026-12-23T01:30:00Z',cutoff:'2026-12-23T00:00:00Z'}},subscribe(){return ()=>{}}} as any)});
 await page.getByRole('button',{name:'Read local evidence'}).focus();await page.keyboard.press('Enter');
 await expect(page.locator('summary')).toHaveCount(9);
 await page.locator('summary').first().focus();await page.keyboard.press('Enter');
 await expect(page.locator('details').first()).toHaveAttribute('open','');
 expect(external).toEqual([]);
});
