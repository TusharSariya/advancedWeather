import { mkdtemp, rm, cp, symlink, readFile, writeFile } from 'node:fs/promises';
import { tmpdir, cpus, platform, arch, release } from 'node:os';
import { resolve, dirname } from 'node:path';
import { fileURLToPath } from 'node:url';
import { execFileSync } from 'node:child_process';
import { createHash } from 'node:crypto';
import { createRequire } from 'node:module';
const here = dirname(fileURLToPath(import.meta.url)), web = resolve(here, '../../..'), repo = resolve(web, '../../..');
const require = createRequire(resolve(web, 'package.json'));
const { chromium } = require('@playwright/test');
const { createServer } = await import(resolve(web, 'node_modules/vite/dist/node/index.js'));
const temp = await mkdtemp(resolve(tmpdir(), 'weather-perf-'));
const original = '5977cb83423354dbc4f613298a7652e648dc0b98';
const report = { measuredAtUTC: new Date().toISOString(), node: process.version, original, expanded: execFileSync('git', ['rev-parse', 'HEAD'], { cwd: repo, encoding: 'utf8' }).trim(), machine: { platform: platform(), arch: arch(), release: release(), cpu: cpus()[0].model }, modes: [] };
let browser;
try {
  execFileSync('git', ['archive', '--format=tar', '-o', resolve(temp, 'original.tar'), original, 'poc/map'], { cwd: repo });
  execFileSync('tar', ['-xf', resolve(temp, 'original.tar'), '-C', temp]);
  const originalWeb = resolve(temp, 'poc/map/web');
  await symlink(resolve(web, 'node_modules'), resolve(originalWeb, 'node_modules'));
  await cp(here, resolve(originalWeb, 'src/extensions/perf'), { recursive: true });
  const originalLock = await readFile(resolve(originalWeb, 'package-lock.json'), 'utf8');
  if (originalLock !== await readFile(resolve(web, 'package-lock.json'), 'utf8')) throw Error('Dependency locks differ');
  execFileSync('python3', ['-B', resolve(repo, 'poc/map/scene/generate.py'), resolve(temp, 'fixture')]);
  const manifest = JSON.parse(await readFile(resolve(temp, 'fixture/manifest.json')));
  browser = await chromium.launch({ channel: 'chrome', headless: true }); report.browser = browser.version();
  for (const [mode, root] of [['original', originalWeb], ['expanded', web]]) {
    const server = await createServer({ root, configFile: false, server: { host: '127.0.0.1', port: 49302, strictPort: true } }); await server.listen();
    const page = await browser.newPage(); const errors = [], warnings = [], requests = [];
    page.on('pageerror', e => errors.push(String(e)));
    page.on('console', m => { if (m.type() === 'warning' && m.text().startsWith('Canvas2D: Multiple readback operations')) warnings.push(m.text()); else if (m.type() === 'warning' || m.type() === 'error') errors.push(m.text()); });
    await page.route('**/*', async route => {
      const url = new URL(route.request().url());
      if (url.hostname !== '127.0.0.1') { errors.push(`External request ${url.origin}`); return route.abort(); }
      if (url.pathname.startsWith('/api/')) {
        requests.push(url.pathname);
        const field = url.pathname.match(/fields\/(slice|raster)\/(A|B)\/(\d+)\/(wind_east|wind_north)$/);
        if (field) {
          const [,kind,scenario,frame,name] = field; const body = Buffer.alloc(327680);
          for(let i=0;i<65536;i++) { body.writeFloatLE(name === 'wind_east' ? 4 : 2, i*4); body[262144+i]=1; }
          const meta = { version:2,simulated:true,scenario,frame:+frame,field:name,valid_utc:manifest.frames[+frame].valid_utc,release_utc:null,actual_availability_utc:null,level_m_agl:0,unit:'m/s',range:[-50,50],byte_count:327680,sha256:createHash('sha256').update(body).digest('hex'),encoding:'float32-le+uint8-validity',grid:{crs:'EPSG:3857',width:256,height:256,bounds:[-60.5,46.25,-52,51.85],bounds_crs:'EPSG:4326',order:'row-major-northwest'}};
          return route.fulfill(kind === 'slice' ? {json:meta} : {body,contentType:'application/octet-stream'});
        }
        const match = url.pathname.match(/\/frames\/(\d+)$/);
        if (match) { const i = +match[1]; return route.fulfill({ body: await readFile(resolve(temp, `fixture/${i}.bin`)), headers: { 'content-type': 'application/octet-stream', 'X-Scene-Id': manifest.scene_id, 'X-Frame-Index': String(i), 'X-Valid-UTC': manifest.frames[i].valid_utc } }); }
        return route.fulfill({ json: manifest });
      }
      return route.continue();
    });
    try {
      await page.goto(`http://127.0.0.1:49302/src/extensions/perf/harness.html?offline=1${mode === 'expanded' ? '&expanded=1' : ''}`);
      await page.waitForFunction(() => window.bench);
      let before = requests.length;
      const seeks = await page.evaluate(() => window.bench.seeks()); seeks.requests = requests.length - before;
      const times = seeks.samples.map(s => s.ms).sort((a,b) => a-b);
      seeks.p50 = times[Math.ceil(times.length * .5)-1]; seeks.p95 = times[Math.ceil(times.length * .95)-1];
      before = requests.length;
      const stale = await page.evaluate(() => window.bench.stale()); stale.requests = requests.length - before;
      before = requests.length;
      const cleanup = await page.evaluate(() => window.bench.cleanup()); cleanup.requests = requests.length - before;
      report.modes.push({ mode, seeks, stale, cleanup, errors, warnings, totalRequests: requests.length });
    } finally { await page.close(); await server.close(); }
  }
} catch (error) { report.fatal = String(error); } finally { await browser?.close(); await rm(temp, { recursive: true, force: true }); }
await writeFile(process.env.PERF_OUTPUT || resolve(tmpdir(), 'weather-perf-results.json'), JSON.stringify(report, null, 2) + '\n');
const failed = Boolean(report.fatal) || report.modes.some(m => m.errors.length || m.seeks.samples.some(s => s.error) || m.seeks.p95 >= 250 || m.seeks.peakDecodedBytes > 64*1024*1024 || m.stale.delayedRequests !== 1 || m.stale.finalStatus !== 'ready' || m.stale.staleCommitted || !m.stale.textAndPixelsMatch || !m.cleanup.deliberateLeakFlagged || m.cleanup.afterDrainAnimationLoops || m.cleanup.cycles.some(c => !c.ready || c.cache || c.sources || c.layers || c.listeners || c.animationLoops));
console.log(JSON.stringify(report.modes.map(m => ({ mode: m.mode, p50: m.seeks.p50, p95: m.seeks.p95, requests: m.totalRequests, errors: m.errors })), null, 2));
if (report.fatal) console.error(report.fatal);
if (failed) process.exitCode = 1;
