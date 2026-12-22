import { chromium } from '@playwright/test';
import assert from 'node:assert/strict';
const browser = await chromium.launch({channel:'chrome',headless:true});
try {
 for(const width of [320,375,1280]) {
  const page = await browser.newPage({viewport:{width,height:900}});
  await page.route('**/*',r=>new URL(r.request().url()).hostname==='127.0.0.1'?r.continue():r.abort());
  await page.goto('http://127.0.0.1:49293/?offline=1');
  await page.getByLabel('Explorer panel').selectOption('access');
  await page.getByRole('button',{name:'Enter simulated trip mode'}).focus(); await page.keyboard.press('Enter');
  for(const scenario of ['closed','short','withheld','expired','late','sightline','assumed']) {
   await page.getByLabel('Remote access scenario').selectOption(scenario);
   await page.getByRole('heading',{name:`leave-now: ${scenario==='closed'?'excluded':scenario==='assumed'?'assumed':'confirmation-required'}`,exact:true}).waitFor();
   await page.getByRole('heading',{name:'home: assumed',exact:true}).waitFor();
  }
  assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
  await page.getByRole('button',{name:'M1 trip mode · Exit'}).click();
  await page.getByText('Enter trip mode to evaluate access.',{exact:true}).waitFor();
  await page.close();
 }
 console.log('Production offline UI scenarios and exit passed at 320/375/1280');
} finally {await browser.close();}
