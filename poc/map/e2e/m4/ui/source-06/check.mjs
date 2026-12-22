import { chromium, expect } from '../../../../web/node_modules/@playwright/test/index.mjs';
const base=process.env.BASE_URL||'http://127.0.0.1:49503';
const browser=await chromium.launch({channel:'chrome',headless:true,args:['--enable-unsafe-swiftshader']});
try {
  for(const width of [320,1280]) {
    const page=await browser.newPage({viewport:{width,height:900}});
    page.setDefaultTimeout(7000);
    const external=[];
    let releaseCatalogue;
    const catalogueGate=new Promise(resolve=>{releaseCatalogue=resolve;});
    let delayed=0;
    await page.route('**/*',async route=>{
      const url=new URL(route.request().url());
      if(url.origin===new URL(base).origin){
        if(url.pathname==='/api/extensions/v1/m3_packages/catalogue'){delayed++;await catalogueGate;}
        return route.continue();
      }
      external.push(url.href);return route.abort();
    });
    await page.goto(base+'/?offline=1&forecast=1');
    const nav=page.getByLabel('Explorer panel');
    await nav.selectOption('m3-cloud');
    await expect.poll(()=>delayed).toBeGreaterThan(0);
    await expect(page.getByLabel('Forecast package',{exact:true})).toBeDisabled();
    releaseCatalogue();
    await expect(page.getByLabel('Forecast package',{exact:true})).toBeEnabled();
    await expect(page.getByLabel('Forecast package',{exact:true})).toHaveValue(/.+/);
    await expect(page.getByLabel('Provider valid time',{exact:true})).toBeEnabled();
    await expect(page.getByLabel('Provider valid time',{exact:true})).toHaveValue(/.+/);
    await expect(page.getByText('Native hourly frames · missing values remain masked.',{exact:true})).toBeVisible();
    const packageBefore=await page.getByLabel('Forecast package',{exact:true}).inputValue();
    const timeBefore=await page.getByLabel('Provider valid time',{exact:true}).inputValue();
    await nav.selectOption('m4-api');
    const open=async()=>{
      await page.getByRole('button',{name:'Inspect local catalogue'}).click();
      const row=page.locator('details').filter({has:page.locator('summary').filter({hasText:'GEPS and REPS'})});
      await row.locator('summary').press('Enter');
      await row.getByRole('button',{name:'Open source view'}).click();
    };
    await open();
    await expect(page.getByRole('heading',{name:'Canadian ensembles: GEPS and REPS'})).toBeVisible();
    await expect(page.getByLabel('Canadian forecast run')).toBeDisabled();
    const product=page.getByLabel('Inspect Canadian product');
    await product.focus();await product.press('r');await product.press('Tab');
    await expect(product).toHaveValue('REPS');
    await expect(page.getByLabel('Canadian forecast run')).toHaveValue('REPS · no qualified run');
    await expect(page.getByText('Retirement status:',{exact:false})).toContainText('2028');
    await page.getByLabel('Canadian cloud field').selectOption('High cloud');
    await expect(page.getByText('High cloud: unavailable for REPS.',{exact:false})).toBeVisible();
    await product.selectOption('GEPS');
    await expect(page.getByText('High cloud: unavailable for GEPS.',{exact:false})).toBeVisible();
    await expect(page.getByText('Retirement status:',{exact:false})).toHaveCount(0);
    await expect(page.getByLabel('Canadian forecast run')).toBeDisabled();
    const overflow=await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth);
    if(overflow)throw Error('Horizontal overflow at '+width);
    const back=page.getByRole('button',{name:'Back to source catalogue'});
    await back.focus();await back.press('Enter');
    await expect(product).toHaveCount(0);
    await open();
    await expect(page.getByLabel('Canadian cloud field')).toHaveValue('Total cloud');
    await expect(page.getByLabel('Inspect Canadian product')).toHaveValue('GEPS');
    await expect(page.getByLabel('Forecast package',{exact:true})).toHaveValue(packageBefore);
    await expect(page.getByLabel('Provider valid time',{exact:true})).toHaveValue(timeBefore);
    if(external.length)throw Error('Unexpected external traffic: '+external.join(', '));
    console.log(`PASS ${width}px: delayed retained catalogue, ready baseline, keyboard, separate missing products, field selection, cleanup, overflow, zero external requests`);
    await page.close();
  }
} finally {await browser.close();}
