import assert from 'node:assert/strict';
import {spawn} from 'node:child_process';
import {once} from 'node:events';
import {createServer} from 'node:net';
import {resolve} from 'node:path';
import {pathToFileURL} from 'node:url';
import {setTimeout as delay} from 'node:timers/promises';

const {chromium} = await import(pathToFileURL(resolve(process.env.PLAYWRIGHT_MODULE)));
const browser = await chromium.launch({channel: 'chrome', headless: true});
const checks = [];

async function freePort() {
    const listener = createServer().listen(0, '127.0.0.1');
    await once(listener, 'listening');
    const {port} = listener.address();
    await new Promise((accept, reject) => listener.close(error => error ? reject(error) : accept()));
    return port;
}

async function check(viewport, isMobile, attempt) {
    const port = await freePort();
    const origin = `http://127.0.0.1:${port}`;
    const child = spawn(process.env.STARTUP_PYTHON || 'python', [
        '-B', '-m', 'poc.map.server.avalon.test_startup_probe', 'serve', String(port),
    ], {stdio: 'ignore'});
    const exited = once(child, 'exit');
    const context = await browser.newContext({viewport, isMobile, hasTouch: isMobile,
        serviceWorkers: 'block'});
    try {
        let ready = false;
        for (let i = 0; i < 100 && child.exitCode === null; i++) {
            try {
                ready = (await fetch(origin + '/avalon')).ok;
            } catch {
                await delay(50);
            }
            if (ready) break;
        }
        assert.ok(ready, 'Fresh Avalon server did not start');

        const external = [];
        const page = await context.newPage();
        await page.route('**/*', route => {
            if (new URL(route.request().url()).origin === origin) return route.continue();
            external.push(true);
            return route.abort();
        });
        page.setDefaultTimeout(8000);
        const start = performance.now();
        let timelineResponse;
        page.on('response', response => {
            if (response.url() === origin + '/timeline') timelineResponse = response;
        });
        await page.goto(origin + '/avalon', {waitUntil: 'domcontentloaded'});
        try {
            await page.getByRole('slider', {name: 'Forecast time'}).inputValue();
            assert.ok(timelineResponse?.ok());
            const timeline = await timelineResponse.json();
            assert.ok(timeline.records.length && !timeline.why, 'Retained timeline degraded');
            assert.deepEqual(external, []);
            return {attempt, isMobile, milliseconds: Math.round(performance.now() - start), external: external.length};
        } catch (error) {
            return {attempt, isMobile, error: error.name, external: external.length};
        }
    } finally {
        await context.close();
        child.kill();
        const [exitCode] = await exited;
        assert.ok(exitCode === null || exitCode === 0, 'Avalon probe exited with an error');
    }
}

try {
    for (let attempt = 1; attempt <= 3; attempt++) {
        for (const isMobile of [false, true]) {
            const viewport = isMobile ? {width: 320, height: 812} : {width: 1280, height: 900};
            const result = await check(viewport, isMobile, attempt);
            checks.push(result);
            console.log(JSON.stringify(result));
        }
    }
    assert.ok(checks.every(check => !check.error), 'A fresh startup failed');
} finally {
    await browser.close();
}
