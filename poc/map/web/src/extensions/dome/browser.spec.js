import { test, expect } from '@playwright/test';
import fs from 'node:fs';
import path from 'node:path';
const root = path.resolve(import.meta.dirname, '../../../../../..');
for (const width of [320,375,1280]) test(`retained angles and negative states ${width}`, async ({ page }) => {
 await page.setViewportSize({width,height:900});
 await page.route('**/*', route => new URL(route.request().url()).hostname === '127.0.0.1' ? route.continue() : route.abort());
 await page.route('**/api/extensions/v1/track/sample?*', async route => {
  const q=new URL(route.request().url()).searchParams; const site=q.get('site');
  const doc=JSON.parse(fs.readFileSync(path.join(root,'docs/experiments/18-jupiter-track',site==='st-johns'?'stjohns.json':'whitbourne.json'),'utf8'));
  const rows=doc.response.result.split('$$SOE')[1].split('$$EOE')[0].trim().split('\n').map((line)=>line.split(','));
  const row=rows.find((r)=>Date.parse(r[0].trim()+' UTC')===Date.parse(q.get('validUTC')));
  const record=row?{site,target:'jupiter',validUTC:q.get('validUTC'),azimuthDeg:+row[3],altitudeDeg:+row[4],convention:'true-north-clockwise;topocentric;AIRLESS',evidence:'computed',cadenceSeconds:1800,assumedElevationM:50,attribution:'NASA/JPL Horizons',sourceVersion:'1',model:'jup365_merged',releaseUTC:null,availableUTC:null,receivedUTC:doc.received_utc}:null;
  await route.fulfill({json:{status:record?'ready':'unavailable',reason:record?null:'no exact sample',record}});
 });
 await page.goto('/?offline=1');
 await page.evaluate(async()=>{const {extensions}=await import('/src/main.ts');(await extensions).select({site:'st-johns',validUTC:'2027-01-10T01:30:00Z'});});
 await page.getByLabel('Explorer panel').selectOption('dome');
 await expect(page.locator('.dome-marker')).toHaveCount(2);
 const rows=page.locator('.dome table tr');
 for(let i=0;i<2;i++) {
  const cells=rows.nth(i+1).locator('td'); const bearing=Number(await cells.nth(1).textContent()), altitude=Number(await cells.nth(2).textContent());
  const mark=page.locator('.dome-marker').nth(i); const x=Number(await mark.getAttribute('cx')), y=Number(await mark.getAttribute('cy'));
  expect(Math.abs(x-(170+140*(90-altitude)/90*Math.sin(bearing*Math.PI/180)))).toBeLessThan(.01);
  expect(Math.abs(y-(170-140*(90-altitude)/90*Math.cos(bearing*Math.PI/180)))).toBeLessThan(.01);
 }
 await page.getByRole('button',{name:'whitbourne',exact:true}).focus(); await page.keyboard.press('Enter');
 await expect(page.getByRole('button',{name:'whitbourne',exact:true})).toHaveAttribute('aria-pressed','true');
 expect(await page.locator('.dome').evaluate(el=>el.scrollWidth<=el.clientWidth)).toBe(true);
 await page.evaluate(async()=>{const {extensions}=await import('/src/main.ts');(await extensions).select({validUTC:'2027-01-10T01:15:00Z'});});
 await expect(page.locator('.dome-marker')).toHaveCount(0);
 await expect(page.locator('.dome')).toContainText('No exact sample');
 await page.evaluate(async()=>{const {extensions}=await import('/src/main.ts');(await extensions).select({site:'unsupported'});});
 await expect(page.locator('.dome path')).toHaveAttribute('d','');
});
test('persistent selector and simulated labels', async ({ page }) => {
 await page.route('**/*', route => new URL(route.request().url()).hostname === '127.0.0.1' ? route.continue() : route.abort());
 await page.goto('/?offline=1');
 await page.getByLabel('Explorer panel').selectOption('dome');
 await expect(page.getByLabel('Dome trajectory site')).toBeVisible();
 await page.evaluate(async () => {
  const { extensions } = await import('/src/main.ts');
  const { setDomeTargetAdapter } = await import('/src/extensions/dome/index.ts');
  setDomeTargetAdapter(() => ({ id: 'synthetic-test', async load(selection) {
   return { version: 1, selection, data: {status:'ready',reason:null,record:{site:selection.site,target:selection.target,validUTC:selection.validUTC,azimuthDeg:90,altitudeDeg:35,evidence:'simulated',provenance:'synthetic test'}}};
  }}));
  (await extensions).select({site:'st-johns',target:'synthetic-test',validUTC:'2027-01-10T01:30:00Z'});
 });
 await expect(page.locator('.dome')).toContainText('simulated examples');
 await expect(page.locator('.dome')).not.toContainText('computed');
 await expect(page.locator('.dome')).not.toContainText('retained');
 await page.evaluate(async()=>{const {extensions}=await import('/src/main.ts');(await extensions).select({site:'unsupported'});});
 await expect(page.locator('.dome')).toContainText('Unsupported pin');
 await expect(page.getByLabel('Dome trajectory site')).toHaveValue('');
 await expect(page.locator('.dome-marker')).toHaveCount(0);
 await page.getByLabel('Dome trajectory site').selectOption('whitbourne');
 await expect(page.locator('.dome-marker')).toHaveCount(2);
});
