import {test, expect, type Page} from '../../web/node_modules/@playwright/test/index.mjs';
import {defaultV4Settings} from '../../server/avalon/v4_settings.mjs';

const valid = '2026-12-23T01:00:00Z';
const layers = ['cloud', 'wind', 'humidity', 'temperature', 'precipitation'];
const labels = ['Total cloud', 'Wind', 'Humidity', 'Temperature', 'Precip.'];
const units = ['%', ' m/s', '%', '°C', ' mm'];
const mapPoint = [-53.343016, 47.391404];
const simulatedFix = [-53.140173, 47.380129];

function contains(point: number[], corners: number[][]) {
  // The audited provider footprints are convex. Include edges and choose the
  // smallest index separately so the expectation is independent of the picker.
  const sides = corners.map(([x, y], i) => {
    const [nextX, nextY] = corners[(i + 1) % corners.length];
    return (nextX - x) * (point[1] - y) - (nextY - y) * (point[0] - x);
  });
  return sides.every(side => side >= -1e-11) || sides.every(side => side <= 1e-11);
}

const selection = (page: Page) => page.evaluate(() => (window as any).AvalonSelection.current());
const readings = (page: Page) => page.evaluate(
  keys => keys.map(key => (window as any).AvalonPoint.read(key)), layers,
);
const nav = (page: Page, name: string) =>
  page.locator('nav').getByRole('button', {name, exact: true}).click();

async function fix(page: Page, point: number[]) {
  await page.getByRole('button', {name: 'Use my location', exact: true}).click();
  const locate = page.getByRole('button', {name: 'Locate once', exact: true});
  await locate.click();
  await page.evaluate(([longitude, latitude]) => {
    (window as any).completeFix({timestamp: Date.now(), coords: {longitude, latitude, accuracy: 37}});
  }, point);
  await expect(page.locator('#device-location-status')).toContainText('Accuracy radius 37 m');
  await page.getByRole('button', {name: 'Close location', exact: true}).click();
}

for (const warm of [false, true]) {
  const width = warm ? 390 : 1366;
  test(warm ? 'warm offline phone replay' : 'cold desktop retained replay', async ({browser, baseURL, request}) => {
    test.setTimeout(420_000);
    const context = await browser.newContext({
      viewport: {width, height: warm ? 844 : 826},
      hasTouch: warm, isMobile: warm, deviceScaleFactor: warm ? 3 : 1,
      serviceWorkers: 'block', reducedMotion: 'reduce',
    });
    const outbound: string[] = [];
    const violations: string[] = [];
    const errors: string[] = [];
    const requests: string[] = [];
    const posts: {model: string, field: string, gridVersion: string, cellId: number}[] = [];
    const secret = /53\.14017|47\.38012/;
    const v4Settings = defaultV4Settings();
    v4Settings.preferences.prices = {drive: .08, excess: 0, wait: 0, regret: 0};
    v4Settings.preferences.switchHurdle = .15;
    await context.route('**/*', async route => {
      const req = route.request(), url = new URL(req.url());
      if (url.origin !== baseURL) {
        outbound.push(url.origin);
        return route.abort();
      }
      requests.push(url.pathname);
      const envelope = JSON.stringify([req.url(), req.headers(), req.postData()]);
      if (secret.test(envelope)) {
        violations.push('raw fix in request');
        return route.abort();
      }
      if (url.pathname === '/avalon/trip-v4') {
        try {
          expect(req.method()).toBe('POST');
          expect(url.search).toBe('');
          expect(req.postDataJSON()).toEqual(v4Settings);
        } catch {
          violations.push('unexpected Trip settings request');
          return route.abort();
        }
        return route.continue();
      }
      if (req.method() !== 'GET') {
        const body = req.postDataJSON();
        if (req.method() !== 'POST' || url.pathname !== '/profile' || url.search ||
            Object.keys(body).sort().join(',') !== 'cellId,field,gridVersion,model' ||
            !['hr', 'wn'].includes(body.model) || !layers.includes(body.field) ||
            !/^avalon-(wn3-res-0p1|hrdps-surface|hrdps-precip)-v1$/.test(body.gridVersion) ||
            !Number.isInteger(body.cellId)) {
          violations.push('unexpected request shape');
          return route.abort();
        }
        posts.push(body);
      }
      return route.continue();
    });
    await context.addInitScript(() => {
      const audit = {calls: 0, history: [] as string[]};
      const state = window as any;
      state.pointAudit = audit;
      Object.defineProperty(navigator, 'geolocation', {
        value: {
          getCurrentPosition(resolve: (fix: unknown) => void) {
            audit.calls++;
            state.completeFix = resolve;
          },
          watchPosition() { throw Error('Unexpected geolocation watch'); },
        },
      });
      for (const method of ['replaceState', 'pushState'] as const) {
        const original = history[method];
        history[method] = function (...args: Parameters<History[typeof method]>) {
          audit.history.push(JSON.stringify(args));
          return original.apply(this, args);
        };
      }
    });
    const page = await context.newPage();
    page.on('pageerror', error => errors.push(error.message));
    page.on('console', message => {
      if (secret.test(message.text())) violations.push('raw fix in console');
      if (message.type() === 'error') errors.push(message.text());
    });

    try {
      const basemaps = Promise.all(['/map.json', '/satellite.json', '/satellite.png'].map(
        path => page.waitForResponse(res => new URL(res.url()).pathname === path && res.ok()),
      ));
      await page.goto('/avalon?layers=all');
      await basemaps;
      await page.waitForFunction(() => typeof hour !== 'undefined' && instants.length > 0);
      await expect.poll(() => selection(page)).toMatchObject({origin: 'preset', presetId: 'stjohns', revision: 0});
      expect(await page.evaluate(() => (window as any).pointAudit.calls)).toBe(0);
      await expect(page.locator('#credit')).toContainText('OpenStreetMap');

      await page.evaluate(utc => setTime(instants.findIndex(time => Date.parse(time) === Date.parse(utc))), valid);
      const verified: Record<string, unknown> = {};
      const timeline = page.getByRole('slider', {name: 'Forecast time'});
      async function compare(model: string, frames: any[], name: string) {
        const point = await selection(page);
        const cells = frames.map(frame => {
          expect(frame.cells?.length, frame.why).toBeGreaterThan(0);
          expect(Date.parse(frame.valid)).toBe(Date.parse(valid));
          if (point.origin === 'preset') return frame.cells.find(cell => cell.index === frame.sites[point.presetId]);
          return frame.cells.filter(cell => contains(point.coordinates, cell.corners)).sort((a, b) => a.index - b.index)[0];
        });
        const values = cells.map((cell, i) => {
          expect(Number.isFinite(cell?.value), name + ' ' + model + ' ' + layers[i]).toBe(true);
          if (layers[i] === 'temperature') return cell.value - 273.15;
          if (layers[i] === 'wind' && model === 'wn') return Math.hypot(cell.u, cell.v);
          return cell.value;
        });
        const displays = values.map((value, i) => value.toFixed(i === 4 ? 3 : 1) + units[i]);
        await expect.poll(async () => (await readings(page)).map(row => row.status)).toEqual(layers.map(() => 'available'));
        const actual = await readings(page);
        for (const [i, row] of actual.entries()) {
          expect(row).toMatchObject({
            model, field: layers[i], cellId: cells[i].index,
            gridVersion: frames[i].gridVersion, units: units[i].trim(),
            evidence: {receipt: frames[i].receipt, units: frames[i].units, source: frames[i].source,
              statistic: frames[i].statistic, initialization: frames[i].initialization},
          });
          expect(Date.parse(row.valid)).toBe(Date.parse(valid));
          expect(row.value).toBeCloseTo(values[i], 5);
          if (point.origin !== 'preset' && layers[i] === 'wind') {
            expect(row.evidence.u).toBeCloseTo(cells[i].u, 5);
            expect(row.evidence.v).toBeCloseTo(cells[i].v, 5);
          }
          if (layers[i] === 'precipitation') {
            expect(Date.parse(row.evidence.intervalEnd)).toBe(Date.parse(valid));
            expect(Date.parse(row.evidence.intervalStart)).toBe(Date.parse(valid) - 3600_000);
          }
          if (point.origin !== 'preset') {
            expect(posts).toContainEqual({model, field: layers[i], gridVersion: row.gridVersion, cellId: row.cellId});
          }
        }
        await page.getByRole('button', {name: 'Expand forecast graphs'}).click();
        await expect(page.locator('body')).toHaveAttribute('data-avalon-timeline', 'expanded');
        for (const [i, key] of layers.entries()) {
          await expect(page.locator('#focus-' + key + ' b')).toHaveText(displays[i]);
        }
        // Verify that navigation and accessible keyboard operation preserve the selection and UTC cursor.
        await timeline.press('ArrowRight');
        await timeline.press('ArrowLeft');
        await nav(page, 'Compare');
        const table = page.getByRole('table', {name: 'Active location'});
        await expect(table.locator('th.sel button')).toHaveAttribute('title', valid);
        for (const [i, label] of labels.entries()) {
          await expect(table.getByRole('row').filter({hasText: label}).locator('td.sel')).toHaveText(displays[i]);
        }
        await nav(page, 'Trip');
        const trip = page.getByRole('region', {name: 'Total cloud', exact: true});
        await expect(trip.locator('.row').filter({has: page.locator('button[title="' + valid + '"]')}).locator('b')).toHaveText(displays[0]);
        await nav(page, 'Map');
        expect(await selection(page)).toEqual(point);
        await page.getByRole('button', {name: 'Show forecast timeline'}).click();
        await expect(page.locator('body')).toHaveAttribute('data-avalon-timeline', 'compact');
        expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(width);
        verified[model + ' ' + name] = {cells: cells.map(cell => cell.index), displays};
      }

      for (const model of ['wn', 'hr']) {
        await page.getByRole('button', {name: 'Reset to St. John’s'}).click();
        await page.locator('.avalon-layers-toggle').click();
        await page.getByLabel('Default forecast model').selectOption(model);
        await page.getByLabel('Wind model', {exact: true}).selectOption(model);
        await page.getByLabel('Background', {exact: true}).selectOption(model === 'wn' ? 'map' : 'satellite');
        await page.locator('.avalon-layers-close').click();
        if (model === 'hr') await expect(page.locator('#credit')).toContainText('2021 Sentinel-2');

        const frames = await Promise.all(layers.map(async field => {
          const response = await request.get('/frame', {params: {model, field, valid}, timeout: 120_000});
          expect(response.ok()).toBe(true);
          return response.json();
        }));
        await expect.poll(async () => (await readings(page)).map(row => [row.model, row.status]))
          .toEqual(layers.map(() => [model, 'available']));
        await compare(model, frames, 'St. John’s');
        await page.getByLabel('Public town').selectOption('whitbourne');
        await compare(model, frames, 'Whitbourne');

        await page.getByRole('button', {name: 'Fit both towns'}).click();
        const hit = await page.evaluate(async point => {
          for (let i = 0; i < 2; i++) await new Promise(resolve => requestAnimationFrame(resolve));
          const [x, y] = (window as any).AvalonSelection.project(point);
          return {x, y, canvas: document.elementFromPoint(x, y)?.tagName};
        }, mapPoint);
        expect(hit.canvas).toBe('CANVAS');
        if (warm) await page.touchscreen.tap(hit.x, hit.y);
        else await page.mouse.click(hit.x, hit.y);
        await expect.poll(() => selection(page)).toMatchObject({origin: 'map'});
        const picked = await selection(page);
        expect(Math.hypot(picked.coordinates[0] - mapPoint[0], picked.coordinates[1] - mapPoint[1]),
          model + ' map hit matches the projected point').toBeLessThan(.01);
        await compare(model, frames, 'map point');

        await fix(page, simulatedFix);
        await expect.poll(() => selection(page)).toMatchObject({origin: 'device', coordinates: simulatedFix});
        await compare(model, frames, 'synthetic fix');
      }
      await timeline.press('End');
      const missing = await readings(page);
      expect(missing.every(row => row.value === null &&
        ['missing_frame', 'expired_or_missing_frame'].includes(row.status))).toBe(true);
      await page.evaluate(utc => setTime(instants.findIndex(time => Date.parse(time) === Date.parse(utc))), valid);
      const before = posts.length;
      await page.evaluate(() => (window as any).AvalonSelection.selectMap([-51.90, 47.50]));
      await expect.poll(async () => (await readings(page)).map(row => [row.status, row.value]))
        .toEqual(layers.map(() => ['outside_coverage', null]));
      expect(posts).toHaveLength(before);
      await nav(page, 'Compare');
      await expect(page.getByRole('table', {name: 'Active location'})).toContainText('Outside retained grid');
      await nav(page, 'Map');

      const audit = await page.evaluate(async () => ({
        calls: (window as any).pointAudit.calls,
        history: (window as any).pointAudit.history,
        local: Object.entries(localStorage),
        session: sessionStorage.length,
        databases: (await indexedDB.databases()).length,
        caches: (await caches.keys()).length,
        cookie: document.cookie,
        url: location.href,
      }));
      expect(audit).toMatchObject({calls: 2, session: 0, databases: 0, caches: 0, cookie: ''});
      expect(audit.local.map(([key]) => key)).toEqual(['avalon.panels.v1']);
      expect(JSON.parse(audit.local[0][1])).toEqual({pinned: false, timeline: 'compact', height: 260});
      expect(secret.test(JSON.stringify(audit))).toBe(false);
      expect(await context.cookies()).toEqual([]);
      await page.reload();
      await expect.poll(() => selection(page)).toMatchObject({origin: 'preset', presetId: 'stjohns', revision: 0});
      expect(await page.evaluate(() => (window as any).pointAudit.calls)).toBe(0);
      expect(outbound).toEqual([]);
      expect(violations).toEqual([]);
      expect(errors).toEqual([]);
      console.log(JSON.stringify({phase: warm ? 'warm' : 'cold', verified, loopbackRequests: requests.length,
        cellProfileRequests: posts.length, outboundRequests: outbound.length}));
    } finally {
      await context.close();
    }
  });
}

test('satellite attribution links clear the forecast controls at every width', async ({page, baseURL}) => {
  await page.route('**/*', route => new URL(route.request().url()).origin === baseURL ?
    route.continue() : route.abort());
  await page.goto('/avalon?layers=all&background=satellite');
  const links = page.locator('#credit a');
  await expect(links).toHaveCount(5);
  await expect(page.getByRole('slider', {name: 'Forecast time'})).toBeVisible();

  for (const [width, height] of [[1366, 768], [1440, 900], [1280, 720], [1024, 768], [390, 844], [320, 680]]) {
    await page.setViewportSize({width, height});
    for (const mode of ['compact', 'expanded']) {
      if (mode === 'expanded') await page.getByRole('button', {name: 'Expand forecast graphs'}).click();
      await expect.poll(() => page.evaluate(() => {
        const box = (selector: string) => document.querySelector(selector)!.getBoundingClientRect();
        const credit = box('#credit');
        const clock = box('.clock'), controls = box('.avalon-timeline-controls'), legend = box('#legend');
        const hitLinks = [...document.querySelectorAll('#credit a')].every(link =>
          [...link.getClientRects()].filter(r => r.width > 0).every(r =>
            link.contains(document.elementFromPoint(r.x + r.width / 2, r.y + r.height / 2))));
        return {hitLinks, inViewport: credit.bottom <= innerHeight, clockClears: clock.bottom <= credit.top,
          controlsClear: controls.bottom <= credit.top, legendClears: legend.bottom <= clock.top,
          noScroll: document.documentElement.scrollWidth === innerWidth &&
            document.documentElement.scrollHeight === innerHeight};
      }), {timeout: 5_000, message: width + ' ' + mode}).toEqual({hitLinks: true, inViewport: true, clockClears: true, controlsClear: true,
        legendClears: true, noScroll: true});
      if (mode === 'compact' && width >= 1024) {
        // The existing overlay check counts the unobstructed area conservatively
        // by the union of the bounds of the visible interfaces.
        const free = await page.evaluate(() => {
          const overlays = document.querySelectorAll(
            'header,.avalon-layers-toggle,.avalon-focus-button,.clock,.zoom,#legend,.avalon-timeline-controls,#credit,#point-tools',
          );
          const boxes = [...overlays].filter(el => el.checkVisibility()).map(el => el.getBoundingClientRect());
          let open = 0;
          for (let y = 0; y < innerHeight; y += 2) {
            for (let x = 0; x < innerWidth; x += 2) {
              if (!boxes.some(r => x >= r.left && x < r.right && y >= r.top && y < r.bottom)) open++;
            }
          }
          return open * 4 / (innerWidth * innerHeight);
        });
        console.log('Compact satellite map area', width, free);
        if (width >= 1366) expect(free).toBeGreaterThan(.85);
      }
      if (mode === 'expanded') {
        const activations: string[] = await page.evaluate(() => {
          const touched: string[] = [];
          (window as any).attributionActivations = touched;
          (document.querySelector('#credit') as HTMLElement).onclick = event => {
            event.preventDefault();
            touched.push((event.target as HTMLAnchorElement).href);
          };
          return touched;
        });
        expect(activations).toEqual([]);
        for (const link of await links.all()) await link.press('Enter');
        expect(await page.evaluate(() => (window as any).attributionActivations.length)).toBe(5);
      }
    }
    await page.getByRole('button', {name: 'Show forecast timeline'}).click();
  }
});
