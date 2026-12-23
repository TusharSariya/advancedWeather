import {test,expect} from '../../web/node_modules/@playwright/test/index.mjs';
import {readFileSync} from 'node:fs';
import {resolve} from 'node:path';
const js=readFileSync(resolve('poc/map/server/avalon/overlay/focus.js'),'utf8');
const css=readFileSync(resolve('poc/map/server/avalon/overlay/focus.css'),'utf8');
async function setup(page:any, width=1366) {
 await page.setViewportSize({width,height:768});
 await page.route('**/*',r=>r.fulfill({body:'<body data-avalon-view="map"><button id="map">Map</button><input aria-label="Hour" value="48"><select aria-label="Model"><option>HRDPS</option></select></body>',contentType:'text/html'}));
 await page.goto('http://localhost/fixture');
 await page.addStyleTag({content:css});
 await page.addScriptTag({content:js});
 await page.evaluate(()=>{const w=window as any;w.state=w.AvalonUI.createState();w.cleanup=w.AvalonUI.focus({root:document.body,state:w.state})});
}
test('focus restoration, typing and sequential dismissal',async({page})=>{
 await setup(page);await page.locator('#map').focus();await page.keyboard.press('f');
 await expect(page.getByRole('button',{name:'Show controls'})).toBeFocused();
 await page.keyboard.press('f');await expect(page.locator('#map')).toBeFocused();
 await page.getByLabel('Hour').focus();await page.keyboard.press('f');
 expect(await page.evaluate(()=>(window as any).state.get().focus)).toBe(false);
 await page.evaluate(()=>(window as any).state.patch({drawer:'open',timeline:'expanded'}));
 await page.locator('#map').focus();await page.keyboard.press('Escape');
 expect(await page.evaluate(()=>(window as any).state.get())).toMatchObject({drawer:'closed',timeline:'expanded'});
 await page.keyboard.press('Escape');
 expect(await page.evaluate(()=>(window as any).state.get().timeline)).toBe('compact');
 await page.getByRole('button',{name:'Focus map'}).click();await page.keyboard.press('Escape');
 await expect(page.getByRole('button',{name:'Focus map'})).toBeFocused();
 await expect(page.getByLabel('Model')).toHaveValue('HRDPS');
});
test('preferences validate, exclude transient data and survive unavailable storage',async({page})=>{
 await setup(page,390);
 const result=await page.evaluate(()=>{
  const w=window as any;
  w.state.patch({pinned:true,drawer:'open',timeline:'expanded',height:100000,focus:true,site:'private'});
  const stored=JSON.parse(localStorage.getItem('avalon.panels.v1')!);
  const reloaded=w.AvalonUI.createState().get();
  localStorage.setItem('avalon.panels.v1','{broken');
  const malformed=w.AvalonUI.createState().get();
  Object.defineProperty(window,'localStorage',{get(){throw Error('disabled')}});
  const disabled=w.AvalonUI.createState();disabled.patch({height:300});
  return {stored,reloaded,malformed,disabled:disabled.get()};
 });
 expect(Object.keys(result.stored).sort()).toEqual(['height','pinned','timeline']);
 expect(result.reloaded.focus).toBe(false);
 expect(result.reloaded.drawer).toBe('closed');
 expect(result.stored.height).toBe(900);
 expect(result.malformed).toMatchObject({pinned:false,timeline:'compact',focus:false});
 expect(result.disabled.height).toBe(300);
 await page.emulateMedia({reducedMotion:'reduce'});
 expect(await page.getByRole('button',{name:'Show controls'}).evaluate(el=>getComputedStyle(el).transitionDuration)).toBe('0s');
});
