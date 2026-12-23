import {test, expect, type Page} from '../../web/node_modules/@playwright/test/index.mjs';

const steps=Array.from({length:6},(_,i)=>'2026-12-23T0'+i+':00:00Z');
const expiry=Date.now()/1000+86400;
const timeline={start:steps[0],end:steps.at(-1),anchor:steps[1],records:[]};
const A=[-53.34,47.38], nearA=[-53.33,47.39], B=[-53.14,47.38];
const units:Record<string,string>={cloud:'%',low:'%',mid:'%',high:'%',humidity:'%',wind:'m/s',temperature:'K',precipitation:'mm'};
const raw:Record<string,number>={cloud:27,low:12,mid:31,high:63,humidity:56,wind:5,temperature:283.15,precipitation:0};
const gridFor=(model:string)=>model==='hr'?'avalon-hrdps-surface-v1':'avalon-wn3-res-0p1-v1';
const point=(page:Page,coordinates:number[])=>page.evaluate(p=>(window as any).AvalonSelection.selectMap(p),coordinates);
const reading=(page:Page,layer:string)=>page.evaluate(k=>(window as any).AvalonPoint.read(k),layer);
const graph=(page:Page,k:string)=>page.locator('#focus-'+k+' b');

async function open(page:Page, origin:string, hold?: (cell:number,field:string)=>Promise<void>) {
 const requests:{model:string,field:string,gridVersion:string,cellId:number}[]=[];
 const cells=(grid:string)=>[A,B].map(([lon,lat],i)=>({
  index:(grid===gridFor('hr')?20:10)+i,lon,lat,
  corners:[[lon-.05,lat-.05],[lon+.05,lat-.05],[lon+.05,lat+.05],[lon-.05,lat+.05]],
 }));
 await page.route('**/*',async route=>{
  const url=new URL(route.request().url());
  if(url.origin!==origin)return route.abort();
  if(url.pathname==='/timeline')return route.fulfill({json:timeline});
  if(url.pathname.startsWith('/geometry/')){
   const gridVersion=url.pathname.split('/').at(-1)!;
   return route.fulfill({json:{gridVersion,cells:cells(gridVersion)}});
  }
  if(url.pathname==='/frame'){
   const field=url.searchParams.get('field')!,model=url.searchParams.get('model')!;
   return route.fulfill({json:{valid:url.searchParams.get('valid'),expires:expiry,units:units[field],receipt:steps[0],
    statistic:'mean',gridVersion:gridFor(model),sites:{stjohns:0,whitbourne:1},cells:[
     {index:0,lon:-52.71,lat:47.56,value:70,u:70,v:0},{index:1,lon:-53.55,lat:47.42,value:80,u:80,v:0},
    ]}});
  }
  if(url.pathname==='/profile'){
   if(route.request().method()==='GET'){
    const model=url.searchParams.get('model'),field=url.searchParams.get('field');
    return route.fulfill({json:{model,field,expires:expiry,frames:steps.map(valid=>({valid,values:[70,80],receipt:steps[0]}))}});
   }
   const requested=route.request().postDataJSON();
   requests.push(requested);
   const {cellId,field,gridVersion}=requested;
   await hold?.(cellId,field);
   const frames=steps.map((valid,i)=>i===5?{valid,status:'missing_frame',value:null}:{
    valid,gridVersion,status:'available',value:raw[field]+(cellId%10)*5+(field==='cloud'?i:0),units:units[field],
    u:3+(cellId%10)*3,v:4,source:'Fixture source',statistic:'fixture',expires:expiry,receipt:steps[0],
   });
   return route.fulfill({json:{...requested,frames,expires:expiry}}).catch(()=>{});
  }
  if(['/map.json','/satellite.json'].includes(url.pathname))return route.fulfill({status:404});
  return route.continue();
 });
 await page.goto('/avalon?layers=all');
 await expect(page.locator('#profile-track')).toBeAttached();
 return requests;
}

test('one resolved point drives all weather and evidence without moving the time or zoom',async({page,baseURL})=>{
 await page.setViewportSize({width:1366,height:826});
 const requests=await open(page,baseURL!);
 await page.getByLabel('Expand forecast graphs').click();
 await page.getByRole('button',{name:'Separate graphs'}).click();
 const cursor=page.getByRole('slider',{name:'Forecast time'});
 await cursor.press('End');
 await page.getByRole('button',{name:'Zoom in',exact:true}).click();
 const scale=()=>page.evaluate(()=>{
  const [a,b]=[[-53.35,47.3],[-53.34,47.3]].map(p=>(window as any).AvalonSelection.project(p));
  return b[0]-a[0];
 });
 const zoom=await scale();
 await point(page,A);
 await expect.poll(()=>reading(page,'cloud')).toMatchObject({status:'missing_frame',cellId:10});
 await expect(graph(page,'cloud')).toHaveText('Unavailable');
 await cursor.press('Home');
 await expect(graph(page,'cloud')).toHaveText('27.0%');
 await expect(page.locator('#custom-pin')).toContainText('27.0%');
 await expect(graph(page,'wind')).toHaveText('5.0 m/s');
 await expect(graph(page,'humidity')).toHaveText('56.0%');
 await expect(graph(page,'temperature')).toHaveText('10.0°C');
 await expect(graph(page,'precipitation')).toHaveText('0.000 mm');
 expect(await scale()).toBeCloseTo(zoom,8);
 await expect(cursor).toHaveValue('0');
 await expect(page.locator('#profile-chart')).toHaveClass('rows');
 const first=await reading(page,'cloud');
 await point(page,nearA);
 await expect.poll(()=>reading(page,'cloud')).toMatchObject({status:'available',cellId:10,value:27});
 expect((await reading(page,'cloud')).offsetM).toBeGreaterThan(first.offsetM);
 await point(page,B);
 await expect(graph(page,'cloud')).toHaveText('32.0%');
 const second=await reading(page,'cloud');
 expect(second).toMatchObject({cellId:11,gridVersion:gridFor('wn'),valid:steps[0],units:'%'});
 expect(requests.every(request=>Object.keys(request).sort().join(',')==='cellId,field,gridVersion,model')).toBe(true);

 await page.locator('.avalon-layers-toggle').click();
 await page.getByText('Source details & limits',{exact:true}).click();
 const details=page.locator('[data-reading="cloud"]');
 await expect(details).toContainText('Source cell 11');
 await expect(details).toContainText('Pin offset');
 await expect(details).toContainText('Valid '+steps[0]);
 await expect(details).toContainText('Fixture source');
 await expect(details).toContainText('Freshness Retained until');
 await page.getByLabel('Temperature model',{exact:true}).selectOption('hr');
 await expect.poll(()=>reading(page,'temperature')).toMatchObject({model:'hr',cellId:21,value:15});
 for(const [field,display] of [['low','17.0%'],['mid','36.0%'],['high','68.0%'],['cloud','32.0%']]){
  await page.getByLabel('Cloud level',{exact:true}).selectOption(field);
  await expect(graph(page,'cloud')).toHaveText(display);
 }
 await page.getByLabel('Cloud cover model',{exact:true}).selectOption('hr');
 await page.getByLabel('Cloud level',{exact:true}).selectOption('high');
 await expect(details).toContainText('Only total cloud available');
 await page.locator('.avalon-layers-close').click();
 await cursor.press('End');
 await expect(cursor).toHaveValue('5');
 await expect(graph(page,'temperature')).toHaveText('Unavailable');
 await expect(page.locator('#profile-chart circle')).toHaveCount(0);
 await cursor.press('Home');
 await expect(graph(page,'temperature')).toHaveText('15.0°C');
 expect(await page.locator('.clock').evaluate(e=>e.scrollHeight<=e.clientHeight)).toBe(true);
 const bounds=(await page.locator('.clock').boundingBox())!;
 expect(bounds.y).toBeGreaterThan(400);
});

test('rapid A–B–A commits all layers together and discards superseded profiles',async({page,baseURL})=>{
 let releaseFirst!:()=>void,releaseSecond!:()=>void,releaseLast!:()=>void;
 const first=new Promise<void>(resolve=>releaseFirst=resolve);
 const second=new Promise<void>(resolve=>releaseSecond=resolve);
 const last=new Promise<void>(resolve=>releaseLast=resolve);
 let aCloud=0;
 const requests=await open(page,baseURL!,async(cell,field)=>{
  if(field==='cloud')await (cell===11?second:++aCloud===1?first:last);
 });
 await expect(graph(page,'cloud')).toHaveText('70.0%');
 await point(page,A);
 await expect.poll(()=>requests.some(r=>r.cellId===10&&r.field==='cloud')).toBe(true);
 await expect(page.locator('#custom-pin')).toContainText('Loading point readings');
 await expect(graph(page,'temperature')).toHaveText('Loading…');
 await point(page,B);
 await expect.poll(()=>requests.some(r=>r.cellId===11&&r.field==='cloud')).toBe(true);
 await point(page,A);
 await expect.poll(()=>aCloud).toBe(2);
 releaseSecond();
 releaseFirst();
 await expect(graph(page,'cloud')).toHaveText('Loading…');
 await expect(graph(page,'temperature')).toHaveText('Loading…');
 releaseLast();
 await expect(graph(page,'cloud')).toHaveText('31.0%');
 await expect(graph(page,'temperature')).toHaveText('10.0°C');
 expect(await reading(page,'cloud')).toMatchObject({revision:3,cellId:10,value:31});
});


for(const phone of [false,true])test.describe(phone?'phone':'desktop',()=>{
 test.use({
  viewport:phone?{width:390,height:844}:{width:1366,height:826},
  hasTouch:phone,isMobile:phone,deviceScaleFactor:phone?3:1,
 });
 test('Compare and Trip keep the pin, forecast window and independent comparison town',async({page,baseURL})=>{
  const requests=await open(page,baseURL!);
  const selection=()=>page.evaluate(()=>(window as any).AvalonSelection.current());
  const nav=(name:string)=>page.locator('nav').getByRole('button',{name,exact:true}).click();
  const article=page.locator('article');
  const active=article.getByRole('table',{name:'Active location'});
  const comparator=article.getByRole('table',{name:'Comparison town'});
  const comparisonTown=article.getByRole('combobox',{name:'Comparison town'});
  const destination=article.getByRole('combobox',{name:'Destination'});
  const tripCloud=article.getByRole('region',{name:'Total cloud',exact:true});
  const cursor=page.getByRole('slider',{name:'Forecast time'});
  const utc=steps[2];

  const [x,y]=await page.evaluate(p=>(window as any).AvalonSelection.project(p),B);
  if(phone)await page.touchscreen.tap(x,y);
  else await page.mouse.click(x,y);
  await expect.poll(selection).toMatchObject({origin:'map',label:'Map point'});
  const selected=await selection();
  await page.getByRole('button',{name:'Expand forecast graphs'}).click();
  await cursor.press('Home');
  await cursor.press('ArrowRight');
  await cursor.press('ArrowRight');
  await expect(graph(page,'cloud')).toHaveText('34.0%');
  await expect(page.locator('#custom-pin')).toContainText('34.0%');
  await expect.poll(()=>reading(page,'cloud')).toMatchObject({valid:utc,cellId:11,value:34});

  await nav('Compare');
  await expect(article.getByRole('heading',{name:'Map point'})).toBeVisible();
  await expect(active.locator('th.sel button')).toHaveAttribute('title',utc);
  for(const [layer,display] of [['Total cloud','34.0%'],['Wind','7.2 m/s'],['Humidity','61.0%'],['Temperature','15.0°C'],['Precip.','5.000 mm']]){
   await expect(active.getByRole('row').filter({hasText:layer}).locator('.sel')).toHaveText(display);
  }
  await expect(comparisonTown).toHaveValue('stjohns');
  await comparisonTown.selectOption('whitbourne');
  await expect(comparator.getByRole('row').filter({hasText:'Total cloud'}).locator('.sel')).toHaveText('80.0%');
  expect(await selection()).toEqual(selected);

  await nav('Trip');
  await expect(destination.locator('option:checked')).toHaveText('Follow weather point · Map point');
  await expect(tripCloud.locator('.row').filter({has:page.locator('button[title="'+utc+'"]')}).locator('b')).toHaveText('34.0%');
  await expect(article).toContainText('Illustrative plan');
  await expect(article).toContainText('Station observations, site imagery, terrain and lighting evidence are unavailable');
  await expect(article.locator('#trip-origin-status')).toHaveText('Trip origin is unset.');
  await expect(article).toContainText('Route, access, target visibility and travel time are unresolved.');
  await expect(article.getByRole('link')).toHaveCount(0);
  await article.getByRole('combobox',{name:'From'}).selectOption('2');
  await article.getByRole('combobox',{name:'Until'}).selectOption('3');
  await nav('Map');
  await expect(cursor).toHaveValue('2');
  await expect(graph(page,'cloud')).toHaveText('34.0%');
  expect(await selection()).toEqual(selected);
  await nav('Compare');
  await expect(comparisonTown).toHaveValue('whitbourne');
  expect(await active.locator('th button').evaluateAll(buttons=>buttons.map(b=>b.title))).toEqual(steps.slice(2,4));
  await nav('Trip');
  await expect(article.getByRole('combobox',{name:'From'})).toHaveValue('2');
  await expect(article.getByRole('combobox',{name:'Until'})).toHaveValue('3');

  const before=requests.length;
  await point(page,[-57,49]);
  await expect(destination.locator('option:checked')).toHaveText('Follow weather point · Map point');
  await expect(article).toContainText('Outside retained forecast coverage');
  await expect(tripCloud.locator('b')).toHaveText(['— Outside retained grid','— Outside retained grid']);
  expect(requests).toHaveLength(before);
  await nav('Compare');
  await expect(active.getByRole('row').filter({hasText:'Total cloud'}).locator('.sel')).toHaveText('— Outside retained grid');
  await expect(comparator.getByRole('row').filter({hasText:'Total cloud'}).locator('.sel')).toHaveText('80.0%');

  await nav('Map');
  await page.getByRole('button',{name:'Reset to St. John’s'}).click();
  await nav('Trip');
  await expect(destination.locator('option:checked')).toHaveText('Follow weather point · St. John’s');
  await expect(tripCloud.locator('b').first()).toHaveText('70.0%');
  await destination.selectOption('whitbourne');
  await expect(tripCloud.locator('b').first()).toHaveText('80.0%');
  expect(await selection()).toMatchObject({presetId:'stjohns'});
  await nav('Compare');
  await expect(comparisonTown).toHaveValue('whitbourne');
  await expect(article).not.toContainText('Both locations are the same town');
  await nav('Map');
  await page.getByLabel('Public town',{exact:true}).selectOption('stjohns');
  await nav('Trip');
  await expect(destination).toHaveValue('whitbourne');
  await expect(tripCloud.locator('b').first()).toHaveText('80.0%');
  await destination.selectOption('');
  await expect(tripCloud.locator('b').first()).toHaveText('70.0%');
  expect(await page.evaluate(()=>document.documentElement.scrollWidth)).toBe(phone?390:1366);
  if(phone){
   await page.setViewportSize({width:320,height:680});
   for(const view of ['Trip','Compare']){
    await nav(view);
    await expect.poll(()=>page.evaluate(()=>{
     const bounds=(selector:string)=>document.querySelector(selector)!.getBoundingClientRect();
     const toolbar=bounds('.profile-toolbar');
     const dates=bounds('#profile-track .profile-dates');
     const plot=bounds('.profile-lines');
     return {
      width:document.documentElement.scrollWidth,
      datesBelowToolbar:dates.top>=toolbar.bottom,
      datesAlignWithPlot:Math.abs(dates.left-plot.left)<1&&Math.abs(dates.bottom-plot.top)<1,
     };
    })).toEqual({width:320,datesBelowToolbar:true,datesAlignWithPlot:true});
   }
  }
 });
});
