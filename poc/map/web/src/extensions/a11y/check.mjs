import { chromium, expect } from '@playwright/test';
import { mkdir, readFile, writeFile } from 'node:fs/promises';
import assert from 'node:assert/strict';
const output = new URL('./local/', import.meta.url);
await mkdir(output, {recursive:true});
const browser = await chromium.launch({channel:'chrome', args:['--enable-unsafe-swiftshader']});
const report = {browser:browser.version(), views:[], defects:[], snapshots:[], negative:[]};
try {
 const page = await browser.newPage({viewport:{width:375,height:900}, reducedMotion:'reduce'});
 await page.route('**/*', r => new URL(r.request().url()).hostname === '127.0.0.1' ? r.continue() : r.abort());
 await page.clock.setFixedTime(new Date('2027-01-10T00:00:00Z'));
 await page.goto('http://127.0.0.1:49301/?offline=1');
 await expect(page.locator('#seek')).toBeEnabled();
 await page.addStyleTag({content:'* {font-family: Arial, sans-serif !important; animation:none !important; transition:none !important}'});
 const nav = page.getByRole('combobox',{name:'Explorer panel'});
 for(let i=0;i<100 && !await nav.evaluate(e=>e===document.activeElement);i++) await page.keyboard.press('Tab');
 await expect(nav).toBeFocused();
 await expect(nav.locator('option[value=sitedemo]')).toBeAttached();
 const options=await nav.locator('option').evaluateAll(es=>es.filter(e=>e.value).map(e=>({value:e.value,text:e.textContent})));
 async function choose(option) {
  await expect(nav).toBeFocused();
  await page.waitForTimeout(1100);
  for(let i=0;i<options.length+1;i++) {
   await page.keyboard.press(option.text.trim()[0].toLowerCase());
   if(await nav.inputValue()===option.value) return;
  }
  throw Error('Keyboard unreachable: '+option.value);
 }
 for(const option of options) {
  await choose(option);
  await expect(page.locator('#extension-shell > div')).not.toHaveText('');
  await expect(page.locator('#extension-shell > div')).not.toHaveText('Feature unavailable');
  console.log('Visited '+option.value);
  if(option.value === 'tripdemo') await expect(page.locator('#extension-shell [role=status]')).not.toContainText('Loading');
  if(option.value === 'replay') await expect(page.getByRole('button',{name:'Enter trip mode',exact:true})).toBeEnabled();
  const semantics = await page.locator('#extension-shell').ariaSnapshot();
  const unnamed = semantics.split('\n').filter(line=>/^\s*- (button|combobox|slider|textbox|checkbox|spinbutton)(:|$)/.test(line));
  if(unnamed.length) report.defects.push({id:option.value,unnamed});
  await writeFile(new URL(option.value+'.aria.txt',output), semantics);
  await page.keyboard.press('Tab');
  const focus=await page.evaluate(()=>document.activeElement?.outerHTML.slice(0,300));
  const inside=await page.evaluate(()=>!!document.activeElement?.closest('#extension-shell'));
  if(!inside) {
   for(let i=0;i<100 && !await nav.evaluate(e=>e===document.activeElement);i++) await page.keyboard.press('Shift+Tab');
  }
  await page.keyboard.press('Escape');
  if(!await nav.evaluate(e=>e===document.activeElement)) {
   report.defects.push(option.value+': Escape from first control did not restore Explorer; Shift+Tab recovery');
   for(let i=0;i<100 && !await nav.evaluate(e=>e===document.activeElement);i++) await page.keyboard.press('Shift+Tab');
   await page.keyboard.press('Escape');
  }
  await expect(nav).toBeFocused(); await expect(nav).toHaveValue('');
  report.views.push({id:option.value,focus,tabRemainedInside:inside});
 }
 await choose(options.find(o=>o.value==='sitedemo'));
 await page.keyboard.press('Tab'); await expect(page.getByRole('button',{name:'Add St. John’s',exact:true})).toBeFocused();
 await page.keyboard.press('Enter'); await page.keyboard.press('Tab');
 await expect(page.getByRole('button',{name:'Add Whitbourne',exact:true})).toBeFocused(); await page.keyboard.press('Enter');
 await expect(page.locator('tr[data-frame="6"]')).toContainText('60 pp');
 await expect(page.locator('.compare-panel table')).toBeVisible();
 await expect(page.locator('.compare-panel [role=status]')).toContainText('Release and actual availability unknown');
 await expect(page.locator('.compare-panel caption')).toContainText('Simulated cloud cover');
 await expect(page.locator('.compare-panel [data-site=st-johns]')).toContainText('% (simulated)');
 await expect(page.locator('.compare-panel th[scope=col]')).toHaveCount(4);
 await expect(page.locator('#seek')).toHaveAttribute('aria-valuetext',/NST/);
 const named=async()=>expect(nav).toHaveAccessibleName('Explorer panel',{timeout:1000});
 await named(); await nav.evaluate(e=>e.removeAttribute('aria-label'));
 try {await named(); throw Error('Name mutation escaped');} catch(e) {if(e.message==='Name mutation escaped') throw e; report.negative.push('Removed Explorer accessible name detected');}
 await page.locator('#extension-shell select').first().evaluate(e=>e.setAttribute('aria-label','Explorer panel'));
 await page.keyboard.press('Escape'); await expect(nav).toBeFocused();
 for(const width of [320,375,1280]) for(const theme of ['dark','red']) {
  await page.setViewportSize({width,height:900});
  await page.goto('http://127.0.0.1:49301/?offline=1');
  await expect(nav.locator('option[value=sitedemo]')).toBeAttached();
  await page.addStyleTag({content:'* {font-family: Arial, sans-serif !important; animation:none !important; transition:none !important}'});
  await page.locator('#seek').fill('6');
  await page.locator('#seek').dispatchEvent('input');
  await nav.selectOption('themes'); await page.getByLabel('Display mode').selectOption(theme);
  await nav.selectOption('sitedemo');
  await page.getByRole('button',{name:'Add St. John’s',exact:true}).click();
  await page.getByRole('button',{name:'Add Whitbourne',exact:true}).click();
  await expect(page.locator('tr[data-frame="6"]')).toContainText('60 pp');
  await expect(page.locator('#valid-time')).toContainText('22:00');
  await page.evaluate(()=>{window.scrollTo(0,0);document.querySelector('#extension-shell').scrollTop=0;});
  await page.waitForTimeout(400);
  assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),'Page overflow');
  const clock=page.locator('#valid-time'); await expect(clock).toBeVisible();
  const unobscured=()=>clock.evaluate(e=>{const r=e.getBoundingClientRect();const hit=document.elementFromPoint(r.x+r.width/2,r.y+r.height/2);return hit===e||e.contains(hit);});
  assert(await unobscured(),'Clock obscured');
  const file=new URL(`${theme}-${width}.png`,output);
  const png=await page.screenshot({animations:'disabled'});
  if(process.env.UPDATE_BASELINES==='1') await writeFile(file,png);
  else assert(png.equals(await readFile(file)),`Visual regression ${theme}-${width}`);
  report.snapshots.push(`${theme}-${width}`);
  await clock.evaluate(e=>{const r=e.getBoundingClientRect();const cover=document.createElement('div');cover.id='a11y-mutation';Object.assign(cover.style,{position:'fixed',left:r.x+'px',top:r.y+'px',width:r.width+'px',height:r.height+'px',background:'magenta',zIndex:'999999'});document.body.append(cover);});
  assert(!await unobscured()); assert(!(await page.screenshot()).equals(png));
  await page.locator('#a11y-mutation').evaluate(e=>e.remove());
 }
 report.negative.push('Obscured clock detected by hit test and screenshot difference in all six variants');
 await writeFile(new URL('report.json',output),JSON.stringify(report,null,2));
 console.log(JSON.stringify(report,null,2));
 assert.deepEqual(report.defects, [], 'Accessibility regressions; inspect local/report.json');
} finally {await browser.close();}
