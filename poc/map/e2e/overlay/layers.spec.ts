import {test,expect} from '../../web/node_modules/@playwright/test/index.mjs';
import {readFileSync} from 'node:fs';
import {resolve} from 'node:path';
const source=resolve('poc/map/server/avalon/overlay');
for(const width of [390,1366])test('drawer preserves controls '+width,async({page})=>{
 await page.setViewportSize({width,height:844});
 await mount(page);
 const toggle=page.locator('.avalon-layers-toggle');
 await toggle.focus();await page.keyboard.press('Enter');
 await expect(page.getByLabel('Model')).toHaveValue('WN3');
 await page.getByLabel('Model').focus();await page.keyboard.press('Escape');
 await expect(toggle).toBeFocused();
 await toggle.click();await page.getByRole('button',{name:'Pin layers',exact:true}).click();
 await page.locator('#map').click({force:true});
 await expect(toggle).toHaveAttribute('aria-expanded','true');
 await page.getByLabel('Opacity').fill('67');
 await page.evaluate(()=>{document.querySelector('aside .row small')!.textContent='4 selected';});
 await expect(toggle).toHaveText('Layers (4)');
 await page.getByRole('button',{name:'Close layers',exact:true}).click();
 await expect(toggle).toBeFocused();
 await toggle.click();await expect(page.getByLabel('Opacity')).toHaveValue('67');
 await expect(page.getByText('Forecast unavailable')).toBeVisible();
 expect(await page.locator('#avalon-layers-panel').evaluate(e=>e.getBoundingClientRect().right)).toBeLessThanOrEqual(width);
 await page.evaluate(()=>(window as any).dispose());
 await expect(page.locator('main > aside')).toHaveCount(1);
 await expect(page.getByLabel('Opacity')).toHaveValue('67');
});

async function mount(page){
 await page.setContent('<body data-avalon-view="map"><main><aside><div class="row"><small>5 selected</small></div><label>Model<select><option>HRDPS</option><option selected>WN3</option></select></label><input type="checkbox" checked><span>Forecast unavailable</span></aside><div id="background"><label>Opacity<input type="range" value="45"></label></div><button id="map">Map</button></main></body>');
 await page.addStyleTag({content:readFileSync(source+'/layers.css','utf8')});
 await page.addScriptTag({content:readFileSync(source+'/layers.js','utf8')});
 await page.evaluate(()=>{
  let value={pinned:false,drawer:'closed',focus:false};const listeners=new Set<()=>void>();
  const state={get:()=>value,patch:p=>{value={...value,...p};listeners.forEach(f=>f());},subscribe:f=>{listeners.add(f);return()=>listeners.delete(f);}};
  (window as any).state=state;
  (window as any).dispose=(window as any).AvalonUI.layers({root:document.body,state});
  document.addEventListener('keydown',e=>{if(e.key==='Escape')state.patch({drawer:'closed',pinned:false});});
 });
}

test('fine pointer delays, cancels, crosses and dismisses preview',async({page})=>{
 await page.setViewportSize({width:1366,height:844});
 await mount(page);
 expect(await page.evaluate(()=>matchMedia('(hover: hover) and (pointer: fine)').matches)).toBe(true);
 const toggle=page.locator('.avalon-layers-toggle');
 await toggle.hover();
 await page.waitForTimeout(100);
 await expect(toggle).toHaveAttribute('aria-expanded','false');
 await page.mouse.move(700,500);
 await page.waitForTimeout(350);
 await expect(toggle).toHaveAttribute('aria-expanded','false');
 await toggle.hover();
 await expect(toggle).toHaveAttribute('aria-expanded','true');
 expect(await page.evaluate(()=>(window as any).state.get().drawer)).toBe('preview');
 // Cross the six-pixel gap within the close grace period.
 const b=(await toggle.boundingBox())!;
 await page.mouse.move(b.x+20,111);
 await page.waitForTimeout(100);
 await page.mouse.move(30,140);
 await page.waitForTimeout(350);
 await expect(toggle).toHaveAttribute('aria-expanded','true');
 await page.getByLabel('Model').focus();
 await page.mouse.move(700,500);
 await page.waitForTimeout(350);
 await expect(toggle).toHaveAttribute('aria-expanded','true');
 await page.locator('#map').focus();
 await expect(toggle).toHaveAttribute('aria-expanded','false');
 await toggle.hover();
 await expect(toggle).toHaveAttribute('aria-expanded','true');
 await page.mouse.move(700,500);
 await page.waitForTimeout(100);
 await expect(toggle).toHaveAttribute('aria-expanded','true');
 await expect(toggle).toHaveAttribute('aria-expanded','false');
});

test('touch tap opens and pins without hover',async({browser})=>{
 const context=await browser.newContext({viewport:{width:390,height:844},hasTouch:true,isMobile:true});
 const page=await context.newPage();
 try{
 await mount(page);
 expect(await page.evaluate(()=>matchMedia('(hover: hover) and (pointer: fine)').matches)).toBe(false);
 const toggle=page.locator('.avalon-layers-toggle');
 await expect(toggle).toHaveAttribute('aria-expanded','false');
 await toggle.tap();
 await expect(toggle).toHaveAttribute('aria-expanded','true');
 await expect(page.getByLabel('Model')).toHaveValue('WN3');
 await page.getByRole('button',{name:'Pin layers',exact:true}).tap();
 await page.touchscreen.tap(380,600);
 await expect(toggle).toHaveAttribute('aria-expanded','true');
 await page.getByRole('button',{name:'Unpin layers',exact:true}).tap();
 await page.touchscreen.tap(380,600);
 await expect(toggle).toHaveAttribute('aria-expanded','false');
 await toggle.tap();
 await page.getByRole('button',{name:'Close layers',exact:true}).tap();
 await expect(toggle).toHaveAttribute('aria-expanded','false');
 }finally{await context.close();}
});
