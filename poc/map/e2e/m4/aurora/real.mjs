import {chromium} from '../../../web/node_modules/playwright-core/index.mjs';
const browser=await chromium.launch({channel:'chrome',args:['--enable-unsafe-swiftshader']});
try {
for(const width of [320,1280]) {
 const page=await browser.newPage({viewport:{width,height:900}}),external=[];
 await page.route('**/*',r=>{const u=new URL(r.request().url());if(!['127.0.0.1','localhost'].includes(u.hostname)){external.push(u.href);return r.abort();}return r.continue();});
 page.setDefaultTimeout(7000);
 await page.goto((process.env.BASE_URL||'http://127.0.0.1:49468')+'/?offline=1&forecast=1');
 await page.locator('select').filter({has:page.locator('option[value="m4-aurora"]')}).selectOption('m4-aurora');
 await page.getByText('Nearest native grid points',{exact:true}).waitFor();
 const table=page.getByRole('table');
 if(await table.locator('td').allTextContents().then(x=>x.join('|'))!== 'St. John’s|307° / 48°|0|Whitbourne|306° / 47°|0')throw Error('anchor values');
 await page.getByRole('combobox').filter({visible:true}).last().selectOption('camera');
 await page.getByText('Nearest native grid points',{exact:true}).waitFor();
 await page.getByText(/272 native grid samples/).waitFor();
 await page.getByRole('button',{name:'Fit OVATION region'}).press('Enter');
 await page.getByText('Regional overlay visible on map.',{exact:true}).waitFor();
 await page.getByLabel('Readiness UTC',{exact:true}).fill('2026-12-22T17:00:00Z');
 await page.getByRole('button',{name:'Read local evidence',exact:true}).press('Enter');
 await page.getByText('Availability: Target is past at readiness',{exact:true}).waitFor();
 if(await page.locator('.aurora-point').count())throw Error('stale points');
 if(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth))throw Error('overflow');
 if(external.length)throw Error('external attempts');
 console.log(width+'px: real cache two zeros, method retained, zero external attempts');
 await page.close();
}
}finally{await browser.close();}
