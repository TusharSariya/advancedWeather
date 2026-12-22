import {chromium,expect} from '../../../web/node_modules/@playwright/test/index.mjs';
const base=process.env.BASE_URL||'http://127.0.0.1:49460';
const b=await chromium.launch({channel:'chrome',args:['--enable-unsafe-swiftshader']});
try{for(const width of [320,1280]){
 const p=await b.newPage({viewport:{width,height:900}});let outside=0;
 await p.route('**/*',r=>{if(new URL(r.request().url()).origin!==base){outside++;return r.abort();}return r.continue();});
 await p.goto(base+'/?offline=1&forecast=1');
 await p.getByRole('slider',{name:'Provider valid time'}).waitFor();
 await p.getByRole('slider',{name:'Provider valid time'}).fill('1');
 await p.getByLabel('Explorer panel').selectOption('m4-wn3-display');
 await expect(p.locator('.m4-wn3-display [data-status]')).toContainText('native ensemble');
 await expect(p.locator('canvas[data-provider-cloud]')).toBeHidden();
 await p.getByRole('button',{name:'Fit WeatherNext region'}).click();
 await p.getByRole('button',{name:'Whitbourne WeatherNext native cell'}).focus();await p.keyboard.press('Enter');
 await expect(p.getByLabel('Inspect WeatherNext native cell')).toHaveValue('295');
 await p.getByLabel('Layer opacity').fill('0.5');
 const before=await p.locator('.m4-wn3-display [data-sites]').textContent();
 await p.getByRole('slider',{name:'Provider valid time'}).fill('2');
 await expect(p.locator('.m4-wn3-display [data-sites]')).not.toHaveText(before??'');
 await expect(p.locator('.m4-wn3-display [data-status]')).toContainText('native ensemble');
 await p.getByRole('slider',{name:'Provider valid time'}).fill('3');
 await expect(p.locator('.m4-wn3-display [data-status]')).toContainText('native ensemble');
 await p.getByLabel('WeatherNext member or statistic').selectOption('member-63');
 await p.getByLabel('Explorer panel').selectOption('m4-source-01');
 await expect(p.getByLabel('WeatherNext member or statistic')).toHaveValue('member-63');
 await expect(p.getByRole('button',{name:'Whitbourne WeatherNext native cell'})).toBeVisible();
 const valid=await p.getByRole('slider',{name:'Provider valid time'}).inputValue();
 for(const field of ['total_cloud_cover','low_cloud_cover','medium_cloud_cover','high_cloud_cover','temperature_2m','dewpoint_temperature_2m','u_component_of_wind_10m','v_component_of_wind_10m']){
 await p.getByLabel('WeatherNext field').selectOption(field);
 await expect(p.locator('.m4-wn3-display [data-status]')).toContainText('native ensemble');
 await expect(p.locator('.m4-wn3-display [data-source]')).toContainText('expires');
 }
 await p.getByLabel('WeatherNext member or statistic').selectOption('p90');
 await expect(p.locator('.m4-wn3-display [data-legend]')).toContainText('p90');
 await p.getByLabel('Inspect WeatherNext native cell').focus();await p.keyboard.press('ArrowDown');
 await expect(p.locator('.m4-wn3-display [data-point]')).toContainText('Native');
 await p.route('**/m4_wn3-display/members?**',r=>r.fulfill({json:{status:'unavailable',cells:[]}}));
 await p.getByLabel('WeatherNext member or statistic').selectOption('p10');
 await expect(p.locator('.m4-wn3-display [data-status]')).toContainText('unavailable');
 await expect(p.locator('.m4-wn3-display [data-sites]')).toHaveText('');
 await expect(p.getByRole('button',{name:'Whitbourne WeatherNext native cell'})).toHaveCount(0);
 if(await p.getByRole('slider',{name:'Provider valid time'}).inputValue()!==valid)throw Error('forecast moved');
 if(await p.evaluate(()=>document.documentElement.scrollWidth>innerWidth))throw Error('overflow');
 await p.getByLabel('Explorer panel').selectOption('m4-api');
 await expect(p.locator('canvas[data-provider-cloud]')).toBeVisible();
 if(outside)throw Error('external traffic');
 console.log(width,'PASS fields, percentiles, masking handoff, keyboard, forecast continuity');
 await p.close();
}}finally{await b.close();}
