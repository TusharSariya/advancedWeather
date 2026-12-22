import {readFileSync,unlinkSync,writeFileSync,lstatSync,realpathSync} from 'node:fs';
import {execFileSync} from 'node:child_process';
import {join,dirname,basename} from 'node:path';
import {test,expect} from '../../../web/node_modules/@playwright/test/index.mjs';
for(const width of [320,1280]) test(`retained cloud ${width}`,async({page},info)=>{
 page.setDefaultTimeout(10000);
 const reference=JSON.parse(execFileSync('python3.14',['-c',"import sqlite3,json,sys; d=json.loads(sqlite3.connect(sys.argv[1]).execute('select receipt from packages').fetchone()[0]); print(json.dumps({f['validUtc']:f['independent'] for f in d['manifest']['frames']}))",join(process.env.M3_DEMO_STORE!,'catalogue.sqlite3')],{encoding:'utf8'}));
 const denied:string[]=[];
 const times=Object.keys(reference).sort();
 const waitForArea=(validUtc:string)=>page.waitForResponse(r=>{
  const url=new URL(r.url());
  return url.origin==='http://127.0.0.1:49373' && url.pathname.endsWith('/area') && url.searchParams.get('validUtc')===validUtc && r.ok();
 });
 await page.route('**/*',r=>new URL(r.request().url()).origin==='http://127.0.0.1:49373'?r.continue():(denied.push(r.request().url()),r.abort()));
 await page.setViewportSize({width,height:1000});
 await page.goto('/?offline=1');
 await expect(page.locator('#readings')).toContainText('Cloud 80%');
 const original=await page.locator('#timeline').innerHTML();
 const initialArea=waitForArea(times[0]);
 await page.getByRole('button',{name:'Forecast',exact:true}).click();
 await expect(page.locator('.m3-cloud')).toContainText('Historical HRDPS');
 const slider=page.getByLabel('Provider valid time');
 await expect(slider).toHaveAttribute('max','3');
 const evidence:any[]=[];
 await expect(page.locator('.m3-cloud')).toContainText('0% clear → 100% overcast');
 for(let i=0;i<4;i++){
  // Subscribe before the action: response headers and JSON parsing can complete
  // independently of the clock's UI update. Never use the last observed response.
  const pending=i?waitForArea(times[i]):initialArea;
  if(i)await slider.press('ArrowRight');
  const response=await pending;
  const url=response.url(),body=await response.json();
  expect(body.provenance.validUtc).toBe(times[i]);
  await expect(slider).toHaveValue(String(i));
  await expect(slider).toHaveAttribute('aria-valuetext',new RegExp(`\\(${times[i]}\\)$`));
  await expect(page.locator('.m3-cloud')).not.toContainText('Loading selected');
  for(const site of ['stjohns','whitbourne']) {
   const value=reference[times[i]][site].value;
   await expect(page.locator('.m3-cloud')).toContainText(`${Number(value.toFixed(3))}% total cloud`);
  }
  expect(body.provenance.synthetic).toBe(false);
  const edge=body.cells.reduce((a:any,b:any)=>a.lat>b.lat?a:b);
  for(const [site,lat,lon] of [['stjohns',47.56,-52.71],['whitbourne',47.42,-53.55],['crop-edge',edge.lat,edge.lon]] as const){
   const u=new URL(url);u.pathname=u.pathname.replace('/area','/point');u.searchParams.set('lat',String(lat));u.searchParams.set('lon',String(lon));
   const point=await (await page.request.get(u.href)).json();
   const cell=site==='crop-edge'?edge:body.cells.find((c:any)=>c.index===body.sites[site]);
   expect(point.cells[0]).toEqual(cell);
   if(site!=='crop-edge') expect({index:cell.index,value:cell.value}).toEqual({index:reference[body.provenance.validUtc][site].index,value:reference[body.provenance.validUtc][site].value});
   if(site!=='crop-edge') await expect(page.locator('.m3-cloud')).toContainText(`${Number(cell.value.toFixed(3))}% total cloud`);
   for(const zoom of [9,11]) {
    const pixels=await page.evaluate(({cell,zoom})=>{
     const map=(window as any).basemap.getMap();map.jumpTo({center:[cell.lon,cell.lat],zoom});
     const canvas=document.querySelector('[data-provider-cloud]') as HTMLCanvasElement;
     const p=map.project([cell.lon,cell.lat]);const d=devicePixelRatio;
     return Array.from(canvas.getContext('2d')!.getImageData(Math.round(p.x*d),Math.round(p.y*d),1,1).data);
    },{cell,zoom});
    const rgb=[Math.round(12+cell.value*2.25),Math.round(40+cell.value*1.98),Math.round(68+cell.value*1.72)];
    rgb.forEach((v,k)=>expect(Math.abs(pixels[k]-v)).toBeLessThanOrEqual(2));
    expect(pixels[3]).toBe(153);
   }
   evidence.push({site,validUtc:body.provenance.validUtc,index:cell.index,value:cell.value,provenance:body.provenance});
  }
 }
 const store=process.env.M3_DEMO_STORE!;
 expect(basename(dirname(store))).toMatch(/^m3-demo-owned-/);
 expect(readFileSync(join(dirname(store),'owner'),'utf8')).toBe('m3-demo');
 expect(realpathSync(store)).toBe(store);
 expect(lstatSync(store).isSymbolicLink()).toBe(false);
 const digest=execFileSync('python3.14',['-c',"import sqlite3,json,sys; d=json.loads(sqlite3.connect(sys.argv[1]).execute('select receipt from packages').fetchone()[0]); print(d['objects'][d['manifest']['frames'][0]['file']]['sha256'])",join(store,'catalogue.sqlite3')],{encoding:'utf8'}).trim();
 expect(digest).toMatch(/^[a-f0-9]{64}$/);
 const file=join(store,'blobs',digest);
 expect(realpathSync(file)).toBe(file);
 const bytes=readFileSync(file);
 try {
  unlinkSync(file);await slider.press('Home');
  await expect(page.locator('.m3-cloud')).toContainText('Frame unavailable');
  await expect(page.locator('.m3-cloud')).not.toContainText('% total cloud');
 } finally {writeFileSync(file,bytes);}
 await slider.press('End');await expect(page.locator('.m3-cloud')).toContainText('% total cloud');
 let release!:()=>void;const gate=new Promise<void>(r=>release=r);let held=false;
 await page.route('**/area?*',async route=>{const response=await route.fetch();held=true;await gate;await route.fulfill({response});});
 await slider.press('Home');await expect.poll(()=>held).toBe(true);
 await page.getByRole('button',{name:'Back to explorer'}).click();release();
 await page.unroute('**/area?*');
 await expect(page.locator('[data-provider-cloud]')).toHaveCount(0);
 await expect(page.locator('#seek')).toHaveAttribute('max','18');
 await expect(page.locator('#readings')).toContainText('Cloud 80%');
 await page.getByRole('button',{name:'Forecast',exact:true}).click();
 await expect(page.locator('.m3-cloud')).toContainText('% total cloud');
 await page.evaluate(()=>(window as any).basemap.fail());

 await expect(page.locator('.m3-cloud')).toContainText('Map renderer unavailable');
 await expect(page.locator('.m3-cloud')).toContainText('% total cloud');

 await page.getByRole('button',{name:'Retry map',exact:true}).click();

 await expect(page.locator('.m3-cloud')).not.toContainText('Map renderer unavailable');
 await slider.press('Home');await expect(slider).toHaveValue('0');
 await expect(page.locator('.m3-cloud')).toContainText('% total cloud');
 await page.getByRole('button',{name:'Back to explorer'}).click();
 expect(await page.locator('#timeline').innerHTML()).toBe(original);
 expect(denied).toEqual([]);
 writeFileSync(info.outputPath('comparisons.json'),JSON.stringify(evidence,null,2));
 await info.attach('comparisons.json',{path:info.outputPath('comparisons.json'),contentType:'application/json'});
});
