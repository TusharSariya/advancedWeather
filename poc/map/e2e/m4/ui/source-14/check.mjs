import {chromium} from '../../../../web/node_modules/@playwright/test/index.mjs';
const base=process.env.BASE_URL||'http://127.0.0.1:49511';
const browser=await chromium.launch({channel:'chrome',args:['--enable-unsafe-swiftshader']});
try{for(const width of [320,1280]){
 const page=await browser.newPage({viewport:{width,height:900}});page.setDefaultTimeout(7000);let external=0;
 await page.route('**/*',r=>{if(new URL(r.request().url()).origin!==base){external++;return r.abort();}return r.continue();});
 await page.goto(base+'/?offline=1&forecast=1');
 await page.getByLabel('Explorer panel').selectOption('m4-api');await page.getByRole('button',{name:'Inspect local catalogue'}).click();
 const item=page.locator('details').filter({has:page.locator('summary',{hasText:'IGRA radiosondes'})});await item.locator('summary').click();await item.getByRole('button',{name:'Open source view'}).click();
 await page.getByRole('heading',{name:'IGRA upper air profiles'}).waitFor();
 await page.getByLabel('Profile field').selectOption('Wind');await page.getByLabel('Vertical coordinate').selectOption('Geopotential height (m)');
 await page.getByLabel('Observer site').selectOption('whitbourne');
 const result=await page.locator('[data-result]').textContent();if(!result.includes('Wind by geopotential height (m) for Whitbourne is unavailable'))throw Error(result);
 if(!await page.getByLabel('Launch station').isDisabled()||!await page.getByLabel('Sounding time').isDisabled())throw Error('Missing launches enabled');
 await page.getByText('Required profile evidence',{exact:true}).focus();await page.keyboard.press('Enter');await page.getByText(/Station identity, location/).waitFor();
 if(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth))throw Error('Overflow');
 await page.getByRole('button',{name:'Back to source catalogue',exact:true}).click();if(await page.locator('[data-result]').count())throw Error('Cleanup');
 if(external)throw Error('External requests '+external);await page.close();console.log('PASS',width,'missing sounding, field/axis/site selection, keyboard, cleanup, zero external requests');
}}finally{await browser.close();}
