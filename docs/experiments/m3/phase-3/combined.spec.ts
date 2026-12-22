import {test,expect} from '../../../../poc/map/web/node_modules/@playwright/test/index.mjs';
for(const width of [320,1280]) test(`combined satellite clock ${width}`,async({page})=>{
 await page.setViewportSize({width,height:900});
 await page.route('**/*',r=>new URL(r.request().url()).hostname==='127.0.0.1'?r.continue():r.abort());
 await page.goto('/?offline=1');
 await page.getByLabel('Explorer panel',{exact:true}).selectOption('m3-satellite');
 const root=page.locator('.m3-satellite');
 const validity=page.getByLabel('Synthetic forecast validity');
 await validity.selectOption({index:1});
 const selected=await validity.inputValue();
 const run=await root.getByText('Synthetic forecast run:',{exact:false}).textContent();
 const valid=await root.getByText('Forecast validity:',{exact:false}).textContent();
 for(const scenario of ['earlier','gap','delayed','expired','earlier']){
  await page.getByLabel('Evidence scenario').selectOption(scenario);
  expect(await validity.inputValue()).toBe(selected);
  expect(await root.getByText('Synthetic forecast run:',{exact:false}).textContent()).toBe(run);
  expect(await root.getByText('Forecast validity:',{exact:false}).textContent()).toBe(valid);
  if(scenario==='earlier'||scenario==='delayed'){
   await expect(root).toContainText(`Scan ${scenario}`);
   await expect(root).toContainText('Overhead: illustrative cloudy cell at both town anchors');
   await expect(root).toContainText('Direction at 10° elevation: unavailable');
   await expect(root).toContainText('Motion unavailable: this schematic contains no registered image pair');
  }else{
   await expect(root.locator('.sat-schematic')).toBeEmpty();
   await expect(root).toContainText('Overhead unavailable');
   await expect(root).toContainText('Motion unavailable: scan gap');
  }
 }
 await page.getByLabel('Show observation').uncheck();
 await expect(root.locator('.sat-schematic')).toContainText('70%');
 expect(await validity.inputValue()).toBe(selected);
 expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true);
});
