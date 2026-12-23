import {test,expect} from '../../web/node_modules/@playwright/test/index.mjs';
for(const [width,height] of [[320,680],[390,844],[1366,768],[1440,900]])test('main overlay composition '+width,async({page,context,baseURL})=>{
 await page.setViewportSize({width,height});
 await context.route('**/*',r=>new URL(r.request().url()).origin===new URL(baseURL!).origin?r.continue():r.abort());
 await page.goto('/avalon?model=hr');
 await expect(page.locator('#profile-track')).toBeAttached({timeout:90000});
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
 await page.waitForTimeout(250);const focus=await area();if(width>700)expect(focus).toBeGreaterThan(.95);
 await page.keyboard.press('Escape');expect(await page.evaluate(()=>({hour,site,scale}))).toEqual(initial);
 expect(await page.evaluate(()=>document.documentElement.scrollWidth-innerWidth)).toBe(0);
 console.log(width,{regular,focus});
});
