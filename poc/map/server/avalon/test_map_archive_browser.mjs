// Archive-backed Avalon map (#963) at desktop and phone widths. All data is synthetic.
//   PLAYWRIGHT_MODULE=/path/to/playwright-core/index.mjs AVALON_TEST_PYTHON=/path/to/python \
//     node --test poc/map/server/avalon/test_map_archive_browser.mjs
import assert from 'node:assert/strict';
import {execFileSync, spawn} from 'node:child_process';
import {once} from 'node:events';
import {mkdtempSync, rmSync} from 'node:fs';
import {createServer} from 'node:net';
import {tmpdir} from 'node:os';
import {join, resolve} from 'node:path';
import test from 'node:test';
import {pathToFileURL} from 'node:url';
import {setTimeout as delay} from 'node:timers/promises';

const PLAYWRIGHT_MODULE = process.env.PLAYWRIGHT_MODULE;
const PYTHON = process.env.AVALON_TEST_PYTHON || 'python';

// Five sources around the current hour; `newer` adds a later IFS run.
const FIXTURE = `
import sys
from datetime import datetime, timedelta, timezone
import numpy as np
from poc.map.server.avalon.nl_archive import NLArchive

directory, mode = sys.argv[1], sys.argv[2]
hour = datetime.now(timezone.utc).replace(minute=0, second=0, microsecond=0)
z = lambda t: t.strftime('%Y-%m-%dT%H:%M:%SZ')
axes = {'lat_axis': [46.5 + 0.25 * i for i in range(9)], 'lon_axis': [-54.5 + 0.25 * i for i in range(9)]}
with NLArchive(directory) as archive:
    def put(source, run, valid, value, members, units='%'):
        shape = (members, 9, 9) if members else (9, 9)
        archive.put_grid_slice(
            source=source, field='total_cloud_cover', array=np.full(shape, value, dtype=np.float32),
            run_utc=z(run), release_utc=z(run), received_utc=z(run), valid_utc=z(valid), revision='r1',
            units=units, grid_meta=axes, member_ids=list(range(members)) if members else None,
            provider_attribution='Synthetic ' + source, licence='Test only')
    run = hour - timedelta(hours=6)
    if mode == 'newer':
        for h in range(-3, 13, 3):
            put('ecmwf-ifs-ens', hour - timedelta(hours=1), hour + timedelta(hours=h), 77, 51)
    else:
        for h in range(-6, 13, 3):
            put('ecmwf-ifs-ens', run, hour + timedelta(hours=h), 11, 51)
            put('ecmwf-aifs-ens', run, hour + timedelta(hours=h), 22, 51)
            put('noaa-gefs-v12', run, hour + timedelta(hours=h), 33, 31)
        for h in range(-5, 13):
            put('eccc-hrdps', run, hour + timedelta(hours=h), 44, 0)
            put('weathernext-3', run, hour + timedelta(hours=h), 0.55, 64, units='1')
`;

async function freePort() {
    const listener = createServer().listen(0, '127.0.0.1');
    await once(listener, 'listening');
    const {port} = listener.address();
    await new Promise((accept, reject) => listener.close(error => error ? reject(error) : accept()));
    return port;
}

function write(directory, mode) {
    execFileSync(PYTHON, ['-B', '-c', FIXTURE, directory, mode], {stdio: ['ignore', 'ignore', 'inherit']});
}

for (const viewport of [{width: 1366, height: 826}, {width: 390, height: 844}]) {
    test(`archive map at ${viewport.width}px`, {skip: !PLAYWRIGHT_MODULE}, async t => {
        const directory = mkdtempSync(join(tmpdir(), 'map-archive-'));
        const archive = join(directory, 'archive');
        write(archive, 'first');
        const port = await freePort();
        const origin = `http://127.0.0.1:${port}`;
        const server = spawn(PYTHON, ['-B', '-c',
            'import sys,uvicorn; from poc.map.server.app import create_app; ' +
            "uvicorn.run(create_app(), host='127.0.0.1', port=int(sys.argv[1]), log_level='warning')", String(port)], {
            stdio: ['ignore', 'ignore', 'inherit'],
            env: {...process.env, ADVANCED_WEATHER_OFFLINE: '1', ADVANCED_WEATHER_NL_ARCHIVE_DIR: archive},
        });
        const exited = once(server, 'exit');
        const {chromium} = await import(pathToFileURL(resolve(PLAYWRIGHT_MODULE)));
        const browser = await chromium.launch(process.env.CHROMIUM_EXECUTABLE
            ? {executablePath: process.env.CHROMIUM_EXECUTABLE} : {channel: 'chrome'});
        try {
            for (let i = 0; i < 100; i++) {
                if (await fetch(origin + '/avalon').then(r => r.ok, () => false)) break;
                await delay(100);
            }
            const context = await browser.newContext({viewport, isMobile: viewport.width < 500,
                hasTouch: viewport.width < 500, serviceWorkers: 'block'});
            const external = [], errors = [];
            await context.route('**/*', route => {
                if (new URL(route.request().url()).origin === origin) return route.continue();
                external.push(route.request().url());
                return route.abort();
            });
            const page = await context.newPage();
            page.on('pageerror', error => errors.push(error.message));
            let loads = 0;
            page.on('load', () => loads++);
            page.setDefaultTimeout(20_000);
            await page.goto(origin + '/avalon');
            await page.waitForFunction(() => typeof get === 'function' && get('cloud')?.cells);

            const opened = await page.evaluate(() => ({mode: dataMode, time: instants[hour],
                models: Object.values(models), legend: document.querySelector('#legend').textContent}));
            assert.equal(opened.mode, 'archive');
            assert.ok(Math.abs(Date.parse(opened.time) - Date.now()) <= 3_600_000, opened.time);
            assert.deepEqual(opened.models,
                ['HRDPS', 'GEFS 31m', 'ECMWF IFS 51m', 'ECMWF AIFS 51m', 'WeatherNext 3']);
            for (const part of ['WeatherNext 3', 'mean of 64 members', 'run ', 'Experimental Data Terms',
                'not an official forecast']) assert.ok(opened.legend.includes(part), part);

            const frameMs = [];
            for (const [model, value, statistic] of [['hr', '44.0%', 'deterministic'],
                ['gefs', '33.0%', 'mean of 31 members'], ['ecmwf-ifs', '11.0%', 'mean of 51 members'],
                ['ecmwf-aifs', '22.0%', 'mean of 51 members'], ['wn', '55.0%', 'mean of 64 members']]) {
                const shown = await page.evaluate(async model => {
                    def = model;
                    const started = performance.now();
                    load();
                    while (!results['cloud' + hour]) await new Promise(done => setTimeout(done, 5));
                    return {ms: performance.now() - started, stj: sample('cloud', 0),
                        cells: get('cloud').cells.length, legend: document.querySelector('#legend').textContent};
                }, model);
                frameMs.push(Math.round(shown.ms));
                assert.equal(shown.stj, value, model);
                assert.equal(shown.cells, 81, model);
                assert.ok(shown.legend.includes(statistic), shown.legend);
            }
            t.diagnostic(`frame ready ms (includes the 90 ms scrub delay): ${frameMs.join(', ')}`);
            assert.ok(Math.max(...frameMs) < 1500, frameMs.join());

            // Past the last step the layer is unavailable, not 0 %, and the model is kept.
            const past = await page.evaluate(async () => {
                def = 'hr';
                setTime(instants.length - 1);
                while (!results['cloud' + hour]) await new Promise(done => setTimeout(done, 5));
                const last = sample('cloud', 0);
                await AvalonArchive.load();
                return {last, model: def, early: (await AvalonArchive.frame('hr', 'cloud', instants[0])).why};
            });
            assert.equal(past.model, 'hr');
            assert.match(past.early, /Before the first HRDPS step/);

            await page.evaluate(() => { def = 'ecmwf-ifs'; setTime(instants.indexOf(forecastTimeline.anchor) + 2); });
            await page.waitForFunction(() => sample('cloud', 0) === '11.0%');
            const chosen = await page.evaluate(() => instants[hour]);
            write(archive, 'newer');
            await page.waitForFunction(() => sample('cloud', 0) === '77.0%');
            assert.equal(await page.evaluate(() => instants[hour]), chosen);
            assert.equal(loads, 1);

            await page.evaluate(() => go('B'));
            await page.locator('table[aria-label="Active location"] td').getByText('77.0%').first().waitFor();
            await page.evaluate(() => go('C'));
            await page.getByText('Trip replays the retained 22 December captures.').waitFor();
            assert.equal(await page.evaluate(() => dataMode), 'retained');
            await page.evaluate(() => go('A'));
            await page.waitForFunction(() => dataMode === 'archive' && sample('cloud', 0) === '77.0%');
            assert.equal(await page.evaluate(() => instants[hour]), chosen);

            assert.equal(await page.evaluate(() => document.documentElement.scrollWidth > innerWidth), false);
            assert.deepEqual(external, []);
            assert.deepEqual(errors, []);
        } finally {
            await browser.close();
            server.kill();
            await exited;
            rmSync(directory, {recursive: true, force: true});
        }
    });
}
