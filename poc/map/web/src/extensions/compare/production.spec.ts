import {test,expect} from '@playwright/test';
import {difference} from './model';
test('matching evidence and identity mismatches',()=>{
 const make = (site: string, cell: [number,number], value: number) => ({
   key: {site, scenario:'A', source:'v1', scene:'newfoundland-evening-v1',validUTC:'2027-01-10T01:30:00Z',target:'jupiter',cutoff:'2027-01-10T00:00:00Z'},
   profile: {cell, scenario:'A', evidence:'simulated', series: Array.from({length:7},()=>({scenario:'A',frame:6,valid_utc:'2027-01-10T01:30:00Z',simulated:true,c:cell[0],r:cell[1],level_m_agl:0,validity:{cloud_total:true},values:{cloud_total:value}}))}
 });
 const a=make('st-johns',[234,198],80), b=make('whitbourne',[209,204],20);
 const diff=()=>difference(a as never,b as never,6);
 expect(diff()).toBe(60);
 b.key.scenario='B'; expect(diff()).toBeNull(); b.key.scenario='A';
 b.profile.scenario='B'; b.profile.series[6].scenario='B'; expect(diff()).toBeNull();
 b.profile.scenario='A'; b.profile.series[6].scenario='A'; expect(diff()).toBe(60);
 b.key.scene='other'; expect(diff()).toBeNull(); b.key.scene=a.key.scene;
 b.profile.cell=[210,204]; expect(diff()).toBeNull(); b.profile.cell=[209,204];
 b.profile.series[6].c=210; expect(diff()).toBeNull(); b.profile.series[6].c=209;
 b.profile.series[6].level_m_agl=500; expect(diff()).toBeNull();
});
for(const width of [320,375,1280]) test(`production comparison ${width}`,async({page})=>{
 await page.route('**/*',r=>new URL(r.request().url()).hostname==='127.0.0.1'?r.continue():r.abort());
 await page.setViewportSize({width,height:900});await page.goto('/?offline=1');
 await page.getByRole('combobox',{name:'Explorer panel'}).selectOption('compare');
 const panel=page.locator('.compare-panel');
 await panel.getByRole('button',{name:'Add St. John’s',exact:true}).click();await panel.getByRole('button',{name:'Add Whitbourne',exact:true}).click();
 await expect(panel.locator('tr[data-frame="6"]')).toContainText('60 pp');
 await expect(panel.locator('.compare-summary')).toContainText('60 pp');
 expect(await panel.locator('.compare-summary').evaluate(e=>e.scrollWidth<=e.clientWidth)).toBeTruthy();
 await expect(panel.locator('[data-site="st-johns"]')).toContainText('80%');
 await expect(panel.locator('[data-site="whitbourne"]')).toContainText('20%');
 await expect(panel.locator('[data-site="st-johns"]')).toContainText('24.1° up');
 await expect(panel.locator('[data-site="whitbourne"]')).toContainText('° bearing');
 await panel.locator('tr[data-frame="14"] button').focus();await page.keyboard.press('Enter');
 await expect(panel.locator('tr[data-frame="14"] button')).toBeFocused();
 await expect(page.locator('#seek')).toHaveValue('14');await expect(panel.locator('[role=status]')).toContainText('Jan 10');
 await expect(panel.locator('tr[data-frame="14"]')).toHaveAttribute('aria-current','true');
 await panel.getByRole('button',{name:'Add Unsupported test point'}).click();await expect(panel.locator('[data-site="unsupported"]')).toContainText('Unknown');
 await panel.getByRole('button',{name:'Remove Unsupported test point'}).click();await expect(panel.locator('[data-site="unsupported"]')).toHaveCount(0);
 expect(await panel.evaluate(e=>e.scrollWidth<=e.clientWidth)).toBeTruthy();
 await page.route('**/fields/point/A/6?**',r=>r.request().url().includes('c=209')?r.fulfill({status:404,body:'missing'}):r.continue());
 await panel.locator('tr[data-frame="6"] button').click();
 await expect(panel.locator('tr[data-frame="6"]')).toContainText('Unavailable');
 await expect(panel.locator('[data-site="st-johns"]')).toContainText('80%');
 await panel.getByRole('button',{name:'Reset comparison'}).click();await expect(panel).toContainText('No sites are ranked');await expect(panel.locator('table')).toHaveCount(0);
});
