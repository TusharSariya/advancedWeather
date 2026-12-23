import {test, expect, type Page} from '../../web/node_modules/@playwright/test/index.mjs';

const bounds = [-54, 47.10, -52.15, 47.88];
const coast = [-53.18, 47.38];
const towns = [[-52.71, 47.56], [-53.55, 47.42]];
const pixelImage = Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVQIW2P4z8DwHwAFgAI/ScLttAAAAABJRU5ErkJggg==','base64');
const anchor = '2026-12-23T01:00:00Z';
const timeline = {start:'2026-12-22T23:00:00Z',end:'2026-12-23T04:00:00Z',anchor,records:[]};

async function open(page:Page, origin:string) {
  await page.route('**/*', async route => {
    const {origin:source, pathname} = new URL(route.request().url());
    if (source!==origin) return route.abort();
    if (pathname==='/timeline') return route.fulfill({json:timeline});
    if (pathname==='/map.json') return route.fulfill({json:{bounds,features:[
      {geometry:{type:'LineString',coordinates:[[-53.23, coast[1]],[-53.13, coast[1]]]},properties:{layer:'coast'}},
    ]}});
    if (pathname==='/satellite.json') return route.fulfill({json:{bounds,year:2021}});
    if (pathname==='/satellite.png') return route.fulfill({body:pixelImage,contentType:'image/png'});
    if (pathname==='/frame') return route.fulfill({json:{why:'Fixture has no weather'}});
    if (pathname==='/profile' || pathname.startsWith('/geometry/')) return route.fulfill({status:404});
    return route.continue();
  });
  await page.goto('/avalon');
  await expect(page.locator('#profile-track')).toBeAttached();
  await expect(page.locator('#credit')).toContainText('OpenStreetMap');
}

const selection = (page:Page) => page.evaluate(()=>(window as any).AvalonSelection.current());
const zoomIn = (page:Page)=>page.getByRole('button',{name:'Zoom in',exact:true});
const fit = (page:Page)=>page.getByRole('button',{name:'Fit both towns',exact:true});
const layers = (page:Page)=>page.locator('.avalon-layers-toggle');

for (const deviceScaleFactor of [1, 2.5]) test.describe('CSS pixels at DPR '+deviceScaleFactor, () => {
  test.use({deviceScaleFactor, viewport:{width:1223,height:817}, reducedMotion:'reduce'});
  test('both backgrounds project the same coastline and town anchors through zoom', async ({page,baseURL})=>{
    await open(page,baseURL!);
    const reference:number[][][]=[];
    for (const background of ['map','satellite']) {
      if (background==='satellite') {
        await layers(page).click();
        await page.getByLabel('Background',{exact:true}).selectOption('satellite');
        await page.locator('.avalon-layers-close').click();
        await expect(page.locator('#credit')).toContainText('2021 Sentinel-2');
      }
      await fit(page).click();
      for(let i=0;i<3;i++){
        const pixels = await page.evaluate(points=>{
          const api = (window as any).AvalonSelection;
          const cv = document.querySelector('canvas')!;
          const r = cv.getBoundingClientRect();
          const ratio = devicePixelRatio;
          if(cv.width !== Math.round(r.width*ratio) || cv.height !== Math.round(r.height*ratio))
            throw Error('Unexpected canvas backing size');
          return points.map(point=>{
            const p = api.project(point);
            const rounded = p.map(Math.round);
            const lonlat = api.unproject(rounded);
            const q = api.project(lonlat);
            const native = cv.getContext('2d')!;
            const color = Array.from(native.getImageData(Math.round(p[0]*cv.width/r.width), Math.round(p[1]*cv.height/r.height),1,1).data);
            return {p, error:Math.hypot(p[0]-q[0],p[1]-q[1]),color};
          });
        },[coast,...towns]);
        for(const result of pixels) expect(result.error).toBeLessThan(1);
        if(background==='map') reference[i]=pixels.map(result=>result.p);
        else for(const [j,result] of pixels.entries()) expect(Math.hypot(...result.p.map((p,k)=>p-reference[i][j][k]))).toBeLessThan(1);
        expect(pixels[0].color).not.toEqual([21,35,46,255]);
        for(const [j,pin] of (await page.locator('#pins .pin').all()).entries()){
          const css = await pin.evaluate(el=>[(el as HTMLElement).style.left,(el as HTMLElement).style.top].map(parseFloat));
          expect(Math.hypot(css[0]-pixels[j+1].p[0],css[1]-pixels[j+1].p[1])).toBeLessThan(1);
        }
        if(i<2) await zoomIn(page).click();
      }
    }
  });
});

test('click, gestures, keyboard, overlays, resize and preset reset',async({page,baseURL})=>{
  await page.setViewportSize({width:1366,height:826});
  await page.emulateMedia({reducedMotion:'reduce'});
  await open(page,baseURL!);
  await page.evaluate(()=>{
    const state = window as any;
    state.revisions = [];
    document.addEventListener('avalon:selectionchange',(e:Event)=>state.revisions.push((e as CustomEvent).detail.revision));
  });
  const initial = await selection(page);
  await zoomIn(page).click();
  await fit(page).click();
  await layers(page).click();
  await page.getByRole('button',{name:'Pin layers',exact:true}).click();
  await page.getByLabel('Layer opacity',{exact:true}).focus();
  await page.keyboard.press('ArrowLeft');
  await page.getByRole('button',{name:'Expand forecast graphs'}).click();
  await page.getByRole('slider',{name:'Forecast time'}).click();
  await page.getByRole('button',{name:'Focus map'}).click();
  await expect(page.getByRole('button',{name:'Show controls'})).toBeVisible();
  await page.keyboard.press('Escape');
  expect(await selection(page)).toEqual(initial);
  await page.mouse.move(900,285);
  await page.mouse.down();
  await page.mouse.move(1000,325,{steps:5});
  await page.mouse.move(900,285,{steps:5});
  await page.mouse.up();
  expect(await selection(page)).toEqual(initial);
  const point = await page.evaluate(()=>{const api=(window as any).AvalonSelection;return api.unproject([1000,245]);});
  await page.mouse.click(1000,245);
  const picked = await selection(page);
  expect(picked).toMatchObject({origin:'map',label:'Map point',revision:1});
  expect(picked.coordinates[0]).toBeCloseTo(point[0],8);
  expect(picked.coordinates[1]).toBeCloseTo(point[1],8);
  expect(await page.evaluate(()=>{const picked=(window as any).AvalonSelection.current();return Object.isFrozen(picked)&&Object.isFrozen(picked.coordinates);})).toBe(true);
  await expect(page.locator('#custom-pin')).toContainText('Point readings unavailable');
  await expect(page.locator('.profile-toolbar')).toContainText('Map point');
  await page.setViewportSize({width:920,height:662});
  expect(await selection(page)).toEqual(picked);
  await expect.poll(()=>page.evaluate(()=>{
    const [x,y]=(window as any).AvalonSelection.project((window as any).AvalonSelection.current().coordinates);
    const hit=document.elementFromPoint(x,y);
    return hit?.tagName!=='CANVAS';
  })).toBe(false);
  const keyboard = page.getByRole('button',{name:'Pick point',exact:true});
  await keyboard.click();
  await expect(page.locator('#point-crosshair')).toBeVisible();
  await page.keyboard.press('ArrowLeft');
  await page.keyboard.press('Escape');
  await expect(keyboard).toBeFocused();
  expect(await selection(page)).toEqual(picked);
  await keyboard.click();
  await page.keyboard.press('Shift+ArrowRight');
  await page.keyboard.press('ArrowUp');
  await page.keyboard.press('Enter');
  const keyed = await selection(page);
  expect(keyed).toMatchObject({revision:2, origin:'map'});
  expect(keyed.coordinates[0]).toBeGreaterThan(picked.coordinates[0]);
  expect(keyed.coordinates[1]).toBeGreaterThan(picked.coordinates[1]);
  await fit(page).click();
  expect(await selection(page)).toEqual(keyed);
  await page.getByRole('button',{name:/^Whitbourne/}).click();
  expect(await selection(page)).toMatchObject({presetId:'whitbourne',origin:'preset',revision:3});
  await page.getByRole('button',{name:'Reset to St. John’s'}).click();
  expect(await selection(page)).toMatchObject({presetId:'stjohns',origin:'preset',revision:4});
  expect(await page.evaluate(()=>(window as any).revisions)).toEqual([1,2,3,4]);
  await expect(page.locator('#custom-pin')).toBeHidden();
});

test.describe('touch',()=>{
  test.use({hasTouch:true,isMobile:true,viewport:{width:390,height:844},deviceScaleFactor:3});
  test('compact town shortcuts leave a custom point readable at 320 CSS pixels',async({page,baseURL})=>{
    await page.setViewportSize({width:320,height:680});
    await open(page,baseURL!);
    await page.evaluate(point=>(window as any).AvalonSelection.selectMap(point),towns[1]);
    const pin = page.locator('#custom-pin');
    await expect(pin).toContainText('Point readings unavailable');
    const stjohns = page.getByRole('button',{name:'St. John’s',exact:true});
    const whitbourne = page.getByRole('button',{name:'Whitbourne',exact:true});
    const card = (await pin.boundingBox())!;
    expect(card.x).toBeGreaterThanOrEqual(0);
    expect(card.x+card.width).toBeLessThanOrEqual(320);
    for (const town of [stjohns,whitbourne]) {
      await expect(town).toHaveClass(/compact/);
      const dot = (await town.boundingBox())!;
      const overlap = dot.x < card.x+card.width && dot.x+dot.width > card.x
        && dot.y < card.y+card.height && dot.y+dot.height > card.y;
      expect(overlap).toBe(false);
    }
    await whitbourne.tap();
    expect(await selection(page)).toMatchObject({origin:'preset',presetId:'whitbourne'});
    await expect(stjohns).not.toHaveClass(/compact/);
    await page.getByLabel('Public town',{exact:true}).selectOption('stjohns');
    expect(await selection(page)).toMatchObject({origin:'preset',presetId:'stjohns'});
  });
  test('tap selects a blank edge, controls preserve the point, and reload restores the preset',async({page,baseURL})=>{
    await open(page,baseURL!);
    await page.getByRole('button',{name:'Zoom out',exact:true}).tap();
    await page.getByRole('button',{name:'Zoom out',exact:true}).tap();
    const result = await page.evaluate(bounds=>{
      const canvas = document.querySelector('canvas')!;
      const context = canvas.getContext('2d')!;
      for (const x of [12, innerWidth-12]) for (let y=170; y<innerHeight; y+=11) {
        if (document.elementFromPoint(x,y)!==canvas) continue;
        const coordinates = (window as any).AvalonSelection.unproject([x,y]);
        if (coordinates[0]>=bounds[0] && coordinates[0]<=bounds[2]
          && coordinates[1]>=bounds[1] && coordinates[1]<=bounds[3]) continue;
        const color=Array.from(context.getImageData(x*devicePixelRatio,y*devicePixelRatio,1,1).data);
        if (color.join(',')==='21,35,46,255') return {x,y,coordinates};
      }
      throw Error('No visible blank map edge in fixture');
    },bounds);
    await page.touchscreen.tap(result.x,result.y);
    await expect.poll(()=>selection(page)).toMatchObject({revision:1,origin:'map'});
    const picked = await selection(page);
    expect(picked).toMatchObject({revision:1,origin:'map'});
    expect(picked.coordinates[0]).toBeCloseTo(result.coordinates[0],8);
    expect(picked.coordinates[1]).toBeCloseTo(result.coordinates[1],8);
    await page.getByRole('button',{name:'Center selected point'}).tap();
    await fit(page).tap();
    expect(await selection(page)).toEqual(picked);
    await page.reload();
    await expect(page.locator('#profile-track')).toBeAttached();
    expect(await selection(page)).toMatchObject({revision:0,origin:'preset',presetId:'stjohns'});
  });
});
