import {test, expect, type Page} from '../../web/node_modules/@playwright/test/index.mjs';
import {defaultV4Settings} from '../../server/avalon/v4_settings.mjs';

const point = [-53.18, 47.38];
const initial = {origin:'preset', presetId:'stjohns', revision:0};

async function open(page:Page, origin:string, mode = 'supported') {
  const requests:string[] = [];
  await page.route('**/*', route => {
    const url = new URL(route.request().url());
    requests.push(url.href);
    if (url.origin !== origin) return route.abort();
    if (url.pathname === '/timeline') return route.fulfill({json:{
      start:'2026-12-22T23:00:00Z', end:'2026-12-23T04:00:00Z', anchor:'2026-12-23T01:00:00Z',records:[],
    }});
    if (url.pathname === '/map.json') return route.fulfill({json:{bounds:[-54,47.1,-52.15,47.88],features:[]}});
    if (mode === 'forecast' && url.pathname === '/frame') return route.fulfill({json:{
      expires:Date.now()/1000+60,sites:{stjohns:0,whitbourne:0},
      cells:[{index:0,lon:-53.18,lat:47.38,value:50,u:2,v:2,corners:[
        [-53.23,47.33],[-53.13,47.33],[-53.13,47.43],[-53.23,47.43],
      ]}],
    }});
    if (mode === 'trip' && url.pathname.startsWith('/geometry/')) {
      const gridVersion = url.pathname.split('/').at(-1);
      return route.fulfill({json:{gridVersion,cells:[{
        index:17,lon:-53.18,lat:47.38,corners:[
          [-53.23,47.33],[-53.13,47.33],[-53.13,47.43],[-53.23,47.43],
        ],
      }]}});
    }
    if (url.pathname.startsWith('/geometry/') ||
        ['/satellite.json','/frame','/profile','/satellite.png'].includes(url.pathname)) {
      return route.fulfill({status:404, json:{}});
    }
    return route.continue();
  });
  await page.addInitScript(mode => {
    const state = {calls:[], watches:0, permissionQueries:0,
      resolve:(_data:unknown) => {}, reject:(_data:unknown) => {}};
    (window as any).gps = state;
    Object.defineProperty(navigator, 'permissions', {value:{query() {
      state.permissionQueries++;
      throw Error('No direct permissions query expected');
    }}});
    Object.defineProperty(navigator, 'geolocation', {value: mode === 'unsupported' ? undefined : {
      getCurrentPosition(resolve:typeof state.resolve, reject:typeof state.reject, options:never) {
        state.calls.push(options);
        state.resolve = resolve;
        state.reject = reject;
      },
      watchPosition() {
        state.watches++;
        throw Error('No position watch expected');
      },
    }});
    if (mode === 'insecure') Object.defineProperty(window, 'isSecureContext', {value:false});
  }, mode);
  await page.goto('/avalon');
  await expect(page.locator('#profile-track')).toBeAttached();
  await expect(page.locator('#credit')).toContainText('OpenStreetMap');
  return requests;
}

const current = (page:Page) => page.evaluate(() => (window as any).AvalonSelection.current());
const calls = (page:Page) => page.evaluate(() => {
  const {calls,watches,permissionQueries} = (window as any).gps;
  return {calls,watches,permissionQueries};
});
const fix = (page:Page, accuracy = 25, age = 0, coordinates = point) =>
  page.evaluate(({accuracy,age,coordinates:[longitude,latitude]}) => {
    (window as any).gps.resolve({timestamp:Date.now()-age,coords:{longitude,latitude,accuracy}});
  }, {accuracy,age,coordinates});
const error = (page:Page, code:number) => page.evaluate(code => (window as any).gps.reject({code}), code);
const toggle = (page:Page) => page.getByRole('button', {name:'Use my location',exact:true});
const status = (page:Page) => page.locator('#device-location-status');

async function requestFix(page:Page) {
  await toggle(page).click();
  await expect(page.locator('#device-location-explainer')).toContainText('network positioning');
  await page.getByRole('button', {name:'Locate once',exact:true}).click();
}

test('only an explicit opt-in sends one request to the mock and draws the meter radius', async ({page,baseURL}) => {
  const requests = await open(page,baseURL!);
  expect(await calls(page)).toEqual({calls:[],watches:0,permissionQueries:0});
  await toggle(page).click();
  expect(await calls(page)).toEqual({calls:[],watches:0,permissionQueries:0});
  await page.getByRole('button', {name:'Locate once',exact:true}).click();
  await expect(status(page)).toHaveText('Locating…');
  expect(await calls(page)).toEqual({
    calls:[{enableHighAccuracy:false,maximumAge:0,timeout:12_000}],watches:0,permissionQueries:0,
  });
  const location = new URL(page.url()).href;
  await fix(page);
  expect(await current(page)).toMatchObject({origin:'device', coordinates:point, accuracyM:25,revision:1});
  expect((await current(page)).fixTimeUtc).toMatch(/Z$/);
  await expect(status(page)).toContainText(/GMT[-−][23]:30 · Accuracy radius 25 m\./);
  const radius = page.locator('#device-location-accuracy circle');
  await expect(radius).toBeVisible();
  const originalRadius = Number(await radius.getAttribute('r'));
  expect(originalRadius).toBeGreaterThan(0);
  await page.getByRole('button', {name:'Zoom in',exact:true}).click();
  await expect.poll(async () => Number(await radius.getAttribute('r'))).toBeGreaterThan(originalRadius);
  expect(page.url()).toBe(location);
  expect(requests.every(url => new URL(url).origin === baseURL)).toBe(true);
  expect(requests.some(url => point.some(coordinate => url.includes(String(coordinate))))).toBe(false);
  expect(await page.evaluate(() => [localStorage.length,sessionStorage.length,document.cookie])).toEqual([0,0,'']);
  await page.reload();
  expect(await current(page)).toMatchObject(initial);
  expect(await calls(page)).toEqual({calls:[],watches:0,permissionQueries:0});
  await expect(radius).toBeHidden();
});

for (const [kind, response, message] of [
  ['denied', (page:Page) => error(page,1), 'Location permission was denied.'],
  ['unavailable', (page:Page) => error(page,2), 'Location is unavailable.'],
  ['timeout', (page:Page) => error(page,3), 'Location request timed out.'],
  ['stale', (page:Page) => fix(page,25,30_001), 'The location fix was stale'],
] as const) {
  test(kind + ' preserves an existing pin and allows retry', async ({page,baseURL}) => {
    await open(page,baseURL!);
    await page.getByLabel('Public town').selectOption('whitbourne');
    const before = await current(page);
    await requestFix(page);
    await response(page);
    await expect(status(page)).toContainText(message);
    await expect(status(page)).toContainText('Pick a point on the map or choose a town.');
    expect(await current(page)).toEqual(before);
    await page.getByRole('button',{name:'Retry',exact:true}).click();
    await fix(page);
    expect(await current(page)).toMatchObject({origin:'device',revision:2});
  });
}

test('a valid fix outside the Avalon crop stays selected with a coverage warning', async ({page,baseURL}) => {
  await open(page,baseURL!);
  await requestFix(page);
  await fix(page,25,0,[-63,45]);
  await expect(status(page)).toContainText('Outside the retained Avalon area. Use Fit to see both towns.');
  const picked = await current(page);
  expect(picked).toMatchObject({origin:'device',coordinates:[-63,45],revision:1});
  await expect(page.locator('#custom-pin')).toContainText('Point readings unavailable');
  await page.getByRole('button',{name:'Fit both towns'}).click();
  expect(await current(page)).toEqual(picked);
  await page.getByRole('button',{name:'Reset to St. John’s'}).click();
  expect(await current(page)).toMatchObject({...initial,revision:2});
  await expect(page.locator('#device-location-accuracy')).toBeHidden();
});

for (const [mode, message] of [
  ['insecure', 'Location needs HTTPS or a trusted local address.'],
  ['unsupported', 'Location is unavailable in this browser.'],
]) {
  test(mode + ' falls back without a position read', async ({page,baseURL}) => {
    await open(page,baseURL!,mode);
    await requestFix(page);
    await expect(status(page)).toContainText(message);
    expect(await calls(page)).toEqual({calls:[],watches:0,permissionQueries:0});
    expect(await current(page)).toMatchObject(initial);
  });
}

test('cancel, a newer map tap, reset and the local deadline invalidate callbacks', async ({page,baseURL}) => {
  await page.clock.install();
  await open(page,baseURL!);
  await requestFix(page);
  await page.getByRole('button',{name:'Cancel location',exact:true}).click();
  await fix(page);
  await expect(status(page)).toHaveText('Location request canceled.');
  expect(await current(page)).toMatchObject(initial);
  await page.getByRole('button',{name:'Retry',exact:true}).click();
  const hit = await page.evaluate(() => {
    const canvas = document.querySelector('canvas')!;
    for (let y = 240; y < innerHeight; y += 12) {
      for (let x = 200; x < innerWidth; x += 30) {
        if (document.elementFromPoint(x,y) === canvas) return {x,y};
      }
    }
    throw Error('No visible map point');
  });
  await page.mouse.click(hit.x,hit.y);
  const picked = await current(page);
  expect(picked).toMatchObject({origin:'map',revision:1});
  await fix(page);
  expect(await current(page)).toEqual(picked);
  await requestFix(page);
  await page.getByRole('button',{name:'Reset to St. John’s'}).click();
  await fix(page);
  expect(await current(page)).toMatchObject({...initial,revision:2});
  await requestFix(page);
  await page.clock.fastForward(12_001);
  await expect(status(page)).toContainText('Location request timed out.');
  await fix(page);
  expect(await current(page)).toMatchObject({...initial,revision:2});
});

test.describe('320 CSS pixels', () => {
  test.use({hasTouch:true,isMobile:true,viewport:{width:320,height:680}});
  test('shows a low accuracy fix and keeps manual refinement accessible', async ({page,baseURL}) => {
    await open(page,baseURL!,'forecast');
    await expect(page.locator('#legend')).toContainText('Other layers');
    await toggle(page).tap();
    const initialPanel = (await page.locator('#device-location').boundingBox())!;
    await page.getByRole('button', {name:'Locate once',exact:true}).tap();
    await fix(page,2200);
    await expect(status(page)).toContainText('Accuracy radius 2,200 m. Low accuracy.');
    expect(await current(page)).toMatchObject({origin:'device',accuracyM:2200});
    await expect(page.locator('#device-location-explainer')).toBeHidden();
    const panel = (await page.locator('#device-location').boundingBox())!;
    const legend = (await page.locator('#legend').boundingBox())!;
    expect(panel.height).toBeLessThan(initialPanel.height);
    expect(legend.y - (panel.y+panel.height)).toBeGreaterThan(130);
    for (const selector of ['#custom-anchor','#custom-pin']) {
      await expect.poll(async () => {
        const box = (await page.locator(selector).boundingBox())!;
        if (box.x < 0 || box.x+box.width > 320) return false;
        return [panel,legend].every(obstacle =>
          box.x+box.width <= obstacle.x || obstacle.x+obstacle.width <= box.x ||
          box.y+box.height <= obstacle.y || obstacle.y+obstacle.height <= box.y);
      }, {message:selector+' clears the location panel and forecast legend'}).toBe(true);
    }
    await page.getByRole('button',{name:'Close location',exact:true}).tap();
    await expect(page.locator('#device-location')).toBeHidden();
    expect(await current(page)).toMatchObject({origin:'device',accuracyM:2200});
    await toggle(page).tap();
    await expect(status(page)).toContainText('Accuracy radius 2,200 m.');
    expect((await calls(page)).calls).toHaveLength(1);
    await page.getByRole('button',{name:'Pick point',exact:true}).tap();
    await page.keyboard.press('ArrowRight');
    await page.keyboard.press('Enter');
    expect(await current(page)).toMatchObject({origin:'map',revision:2});
    expect(await current(page)).not.toHaveProperty('accuracyM');
    await expect(status(page)).toBeEmpty();
    await expect(page.locator('#device-location-accuracy')).toBeHidden();
  });
});

for (const phone of [false,true]) test.describe(phone ? 'Trip origin on phone' : 'Trip origin on desktop', () => {
  test.use({
    viewport:phone ? {width:320,height:680} : {width:1366,height:826},
    hasTouch:phone, isMobile:phone,
  });

  test('saves and clears origin independently with external traffic blocked', async ({page,baseURL}) => {
    const requests: {url:string,method:string,body:string|null}[] = [];
    const messages:string[] = [];
    const downloads:string[] = [];
    const exits:string[] = [];
    page.on('request',request => requests.push({url:request.url(),method:request.method(),body:request.postData()}));
    page.on('console',message => messages.push(message.text()));
    page.on('pageerror',error => exits.push(error.message));
    page.on('download',download => downloads.push(download.suggestedFilename()));
    await open(page,baseURL!,'trip');
    const trip = () => page.evaluate(() => (window as any).AvalonTrip.current());
    const nav = (name:string) => page.locator('nav').getByRole('button',{name,exact:true}).press('Enter');
    const originStatus = page.locator('#trip-origin-status');
    const source = page.getByLabel('Trip origin source');
    const destination = page.getByLabel('Destination',{exact:true});
    const set = page.getByRole('button',{name:'Set origin',exact:true});
    const clear = page.getByRole('button',{name:'Clear origin',exact:true});

    await requestFix(page);
    await error(page,1);
    await expect(status(page)).toContainText('Location permission was denied.');
    await nav('Trip');
    await expect(page.getByText('Retained provider evidence')).toBeVisible();
    await expect(originStatus).toHaveText('Trip origin is unset.');
    await source.focus();
    await page.keyboard.press('Tab');
    await expect(set).toBeFocused();
    await page.keyboard.press('Enter');
    await expect(originStatus).toHaveText('St. John’s');
    await destination.selectOption('whitbourne');
    await expect(destination).toHaveValue('whitbourne');
    const townState = await trip();
    expect(townState).toMatchObject({origin:{kind:'preset',presetId:'stjohns'},destinationId:'whitbourne'});
    expect(new Set([townState.origin.id,townState.destinationId,townState.weatherSelectionId]).size).toBe(3);

    await nav('Map');
    await page.getByRole('button',{name:'Pick point',exact:true}).press('Enter');
    await page.keyboard.press('ArrowRight');
    await page.keyboard.press('Enter');
    expect(await current(page)).toMatchObject({origin:'map'});
    expect(await trip()).toMatchObject({origin:townState.origin,destinationId:'whitbourne'});
    expect((await trip()).weatherSelectionId).not.toBe(townState.weatherSelectionId);
    await nav('Trip');
    await source.selectOption('inspected');
    await set.press('Enter');
    await expect(originStatus).toHaveText('Map point');
    expect((await trip()).origin.kind).toBe('map');

    await nav('Map');
    await requestFix(page);
    await fix(page,50);
    await expect(status(page)).toContainText('Accuracy radius 50 m.');
    expect((await trip()).origin.kind).toBe('map');
    await nav('Trip');
    await expect(source).toHaveValue('inspected');
    await expect.poll(() => requests.some(({body})=>body?.includes('"cellId":17'))).toBe(true);
    const beforeOriginActions = requests.length;
    await set.press('Enter');
    await expect(originStatus).toHaveText('Device location · Accuracy radius 50 m');
    expect((await trip()).origin).toMatchObject({kind:'device',accuracyM:50,fixTimeUtc:expect.stringMatching(/Z$/)});
    expect(requests).toHaveLength(beforeOriginActions);

    await nav('Map');
    await page.getByLabel('Public town').selectOption('whitbourne');
    await nav('Trip');
    await expect(originStatus).toHaveText('Device location · Accuracy radius 50 m');
    const beforeClear = requests.length;
    await set.focus();
    await page.keyboard.press('Tab');
    await expect(clear).toBeFocused();
    await page.keyboard.press('Enter');
    await expect(set).toBeFocused();
    await expect(originStatus).toHaveText('Trip origin is unset.');
    expect(await trip()).toMatchObject({origin:null,destinationId:'whitbourne'});
    expect(requests).toHaveLength(beforeClear);
    await expect(page.locator('#device-location-accuracy')).toBeHidden();
    expect(await current(page)).toMatchObject({origin:'preset',presetId:'whitbourne'});
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(phone?320:1366);

    expect(requests.every(({url}) => new URL(url).origin === baseURL)).toBe(true);
    const v4Settings = defaultV4Settings();
    v4Settings.preferences.prices = {drive: .08, excess: 0, wait: 0, regret: 0};
    v4Settings.preferences.switchHurdle = .15;
    const tripPosts = requests.filter(({url}) => new URL(url).pathname === '/avalon/trip-v4');
    expect(tripPosts).toHaveLength(1);
    for (const {url,method,body} of requests) {
      if (new URL(url).pathname === '/avalon/trip-v4') {
        expect(url).toBe(baseURL + '/avalon/trip-v4');
        expect(method).toBe('POST');
        expect(JSON.parse(body!)).toEqual(v4Settings);
      } else if (body) {
        expect(Object.keys(JSON.parse(body)).sort()).toEqual(['cellId','field','gridVersion','model']);
      }
      for (const coordinate of point) expect(url + (body??'')).not.toContain(String(coordinate));
    }
    const browserState = await page.evaluate(async () => ({
      url: location.href, history: history.state, local: Object.entries(localStorage),
      session: Object.entries(sessionStorage), cookies: document.cookie,
      cache: await caches.keys(), databases: await indexedDB.databases(),
    }));
    for (const coordinate of point) {
      expect(JSON.stringify({browserState,messages})).not.toContain(String(coordinate));
    }
    expect(browserState).toMatchObject({history:null,session:[],cookies:'',cache:[],databases:[]});
    expect(downloads).toEqual([]);
    expect(exits).toEqual([]);
    await page.reload();
    await expect(originStatus).toHaveText('Trip origin is unset.');
    expect(await trip()).toMatchObject({origin:null,destinationId:null});
    expect(await current(page)).toMatchObject(initial);
  });
});
