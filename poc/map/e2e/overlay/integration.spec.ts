import {test,expect,type Page} from '../../web/node_modules/@playwright/test/index.mjs';
async function settleLayout(page:Page){
 await page.evaluate(async()=>{
  const frame=()=>new Promise<void>(resolve=>requestAnimationFrame(()=>resolve()));
  await frame();
  await Promise.allSettled(document.getAnimations()
   .filter(animation=>Number.isFinite(animation.effect?.getComputedTiming().endTime))
   .map(animation=>animation.finished));
  await frame();
 });
}

for(const [width,height,emptyCache] of [[320,680],[390,844],[1366,768],[1440,900],[1366,768,true]] as const)test('main overlay composition '+width+(emptyCache?' with empty cache':''),async({page,context,baseURL})=>{
 await page.setViewportSize({width,height});
 await context.route('**/*',r=>{
  const url=new URL(r.request().url());
  if(url.origin!==new URL(baseURL!).origin)return r.abort();
  if(emptyCache){
   if(url.pathname==='/timeline')return r.fulfill({json:{
    start:'2026-12-21T22:00:00Z',end:'2026-12-22T22:00:00Z',anchor:'2026-12-22T22:00:00Z',
    records:[],why:'No readable retained forecasts. Open Explorer to use the illustrative scenes.',
   }});
   if(['/frame','/profile'].includes(url.pathname))return r.fulfill({json:{why:'Retained forecast unavailable'}});
   if(['/map.json','/satellite.json'].includes(url.pathname))return r.fulfill({status:404});
  }
  return r.continue();
 });
 const basemaps=Promise.all(['/map.json','/satellite.json'].map(async path=>{
  const response=await page.waitForResponse(result=>new URL(result.url()).pathname===path);
  await response.finished();
 }));
 await page.goto('/avalon?model=hr');
 await basemaps;
 await expect(page.locator('#profile-track')).toBeAttached({timeout:90000});
 await page.waitForFunction(()=>{
  const legend=document.querySelector('#legend');
  return legend?.querySelector('.tags')&&!legend.textContent?.includes('Loading…')&&profilePending.size===0;
 });
 await settleLayout(page);
 const initial=await page.evaluate(()=>({hour,site,scale}));
 const area=async()=>page.evaluate(()=>{
 const boxes=[...document.querySelectorAll('header,.avalon-layers-toggle,.avalon-focus-button,.clock,.zoom,.loc,#legend,.avalon-timeline-controls,#credit,#point-tools')].filter(e=>e.checkVisibility({visibilityProperty:true,opacityProperty:true})).map(e=>e.getBoundingClientRect());
 let open=0;for(let y=0;y<innerHeight;y+=2)for(let x=0;x<innerWidth;x+=2)if(!boxes.some(r=>x>=r.left&&x<r.right&&y>=r.top&&y<r.bottom))open++;
 return open*4/innerWidth/innerHeight;
 });
 const regular=await area();if(width>700)expect(regular).toBeGreaterThan(.85);
 await page.locator('.avalon-layers-toggle').click();await expect(page.getByLabel('Default forecast model')).toBeVisible();
 await page.locator('.avalon-layers-close').click();
 await page.getByRole('button',{name:'Expand forecast graphs',exact:true}).click();
 await expect(page.locator('#profile-chart')).toBeVisible();
 await page.locator('.avalon-focus-button').click();
 await settleLayout(page);const focus=await area();if(width>700)expect(focus).toBeGreaterThan(.95);
 await page.keyboard.press('Escape');expect(await page.evaluate(()=>({hour,site,scale}))).toEqual(initial);
 expect(await page.evaluate(()=>document.documentElement.scrollWidth-innerWidth)).toBe(0);
 console.log(width,{regular,focus});
});
