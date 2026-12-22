import {test,expect} from '@playwright/test';
import {computeTrip} from './model';
import {BASELINE} from '../timeline/model';
test('computation',()=>{expect(computeTrip(BASELINE).map(r=>r.usableMinutes)).toEqual([20,20,5]);expect(computeTrip({...BASELINE,delay:15})[1].usableMinutes).toBe(5);});
for(const width of [320,375,1280]) test(`handoff ${width}`,async({page})=>{
 await page.route('**/*',r=>new URL(r.request().url()).hostname==='127.0.0.1'?r.continue():r.abort());
 await page.setViewportSize({width,height:900});await page.goto('/?offline=1');
 await page.getByRole('combobox',{name:'Explorer panel'}).selectOption('sitedemo');
 await page.getByRole('button',{name:'Add St. John’s',exact:true}).click();await page.getByRole('button',{name:'Add Whitbourne',exact:true}).click();
 const prior=await page.locator('#seek').inputValue();
 await page.getByRole('button',{name:'Preview trip switch'}).focus();await page.keyboard.press('Enter');await page.keyboard.press('Tab');await page.keyboard.press('Enter');
 const root=page.locator('.tripdemo'), now=root.locator('[data-option=leave-now]');
 await expect(now).toContainText('20 usable minutes');await expect(now).toContainText('0 extra minutes');await expect(root.locator('[data-option=leave-later]')).toContainText('Goal missed');await expect(root.locator('h2')).toBeFocused();
 for(const [scenario,expected] of [['home-cloudy','20 extra minutes'],['deadline','0 usable minutes'],['delay','5 usable minutes'],['unknown','confirmation-required'],['clearance','SIGHTLINE_UNKNOWN'],['unobserved','Unknown outcome']]) {await root.getByRole('combobox').selectOption(scenario);await expect(now).toContainText(expected);}
 await root.getByRole('button',{name:'Reset trip'}).click();await expect(now).toContainText('20 usable minutes');expect(await root.evaluate(e=>e.scrollWidth<=e.clientWidth)).toBeTruthy();
 await root.getByRole('button',{name:'Return to map'}).click();await expect(page.locator('#seek')).toHaveValue(prior);await expect(page.getByRole('button',{name:'Preview trip switch'})).toBeFocused();
 await page.route('**/api/extensions/v1/replay?**',r=>r.fulfill({json:{version:9}}));await page.getByRole('combobox',{name:'Explorer panel'}).selectOption('tripdemo');await expect(root).toContainText('missing or invalid');await expect(root.locator('article')).toHaveCount(0);
});
