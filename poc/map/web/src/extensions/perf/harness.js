import { mountControls, formatTime } from '../../controls/index.ts';
import { FrameController } from '../../frames/index.ts';
import { WeatherRenderer } from '../../weather/index.ts';
import contract from '../../frames/contract.json';
const expanded = new URLSearchParams(location.search).has('expanded');
const raf = window.requestAnimationFrame.bind(window), cancel = window.cancelAnimationFrame.bind(window);
const loops = new Set();
window.requestAnimationFrame = fn => { const id = raf(t => { loops.delete(id); fn(t); }); loops.add(id); return id; };
window.cancelAnimationFrame = id => { loops.delete(id); cancel(id); };
const pause = ms => new Promise(r => setTimeout(r, ms));
class MapStub {
  sources = new Map(); layers = new Map(); listeners = new Map(); canvas = document.createElement('canvas');
  on(name, fn) { if (!this.listeners.has(name)) this.listeners.set(name, new Set()); this.listeners.get(name).add(fn); }
  off(name, fn) { this.listeners.get(name)?.delete(fn); }
  resize() {} fitBounds() {}
  getContainer() { return app; }
  getCanvas() { return this.canvas; }
  getCanvasContainer() { this.canvas.style.cssText = 'width:640px;height:480px'; app.append(this.canvas); return app; }
  unproject([x,y]) { return { lng: -60.5+x/640*8.5, lat: 51.85-y/480*5.6 }; }
  project([lng,lat]) { return {x:(lng+60.5)/8.5*640,y:(51.85-lat)/5.6*480}; }
  getLayer(id) { return this.layers.get(id); }
  getSource(id) { return this.sources.get(id); }
  addSource(id, source) { this.sources.set(id, source); }
  addLayer(layer) { this.layers.set(layer.id, structuredClone(layer)); }
  removeLayer(id) { this.layers.delete(id); }
  removeSource(id) { this.sources.delete(id); }
  setLayoutProperty(id, key, value) { this.layers.get(id).layout[key] = value; }
  setPaintProperty() {} setPitch() {} setBearing() {} triggerRepaint() {}
}
let map, controls, runtime;
const app = document.querySelector('#app');
async function mount(reuse = false) {
  if (!reuse) {
  app.innerHTML = '<div id="map"></div><button id="fit">Fit</button><footer>Offline stub</footer><div class="intro"></div><div class="prototype"></div><aside id="layer-controls"></aside><section id="timeline"></section><section id="readout"></section>';
  map = new MapStub();
  const basemap = { getMap: () => map, labelLayer: () => undefined, getState: () => 'ready', getGeneration: () => 1, fit() {} };
  controls = mountControls(app, basemap);
  }
  const basemap = { getMap: () => map, labelLayer: () => undefined, getState: () => 'ready', getGeneration: () => 1, fit() {} };
  if (expanded) {
    const load = path => import(/* @vite-ignore */ path);
    const { mountExtensions } = await load('../runtime.ts');
    runtime = await mountExtensions(app, basemap, controls);
    const nav = app.querySelector('select[aria-label="Explorer panel"]');
    nav.value = 'wind'; nav.dispatchEvent(new Event('change'));
    const button = [...app.querySelectorAll('button')].find(b => b.textContent === 'Animate particles');
    if (!button) throw Error('Wind panel did not mount'); button.click();
  }
  await waitReady(6);
}
function cacheBytes(controller) {
  return [...controller.cache.values()].reduce((n, f) => n + (f.cloud.length + f.fog.length) * 8, 0);
}
function pixelMatches(index) {
  const frame = controls.clock.state.displayed;
  if (!frame || frame.index !== index) return false;
  for (const plane of ['cloud', 'fog']) {
    const source = map.sources.get(`weather-${plane}`);
    if (!source) return false;
    const ctx = source.canvas.getContext('2d');
    // Sample an entire row, independently derive alpha from the committed fixture.
    const pixels = ctx.getImageData(0, 400, 1024, 1).data;
    if (plane === 'cloud' && !pixels.some((v, i) => i % 4 === 3 && v > 0)) return false;
    for (let x = 0; x < 1024; x++) {
      const v = frame[plane][100 * 256 + Math.floor(x / 4)];
      const alpha = v === 255 ? ((x + 400) % 4 === 0 || (x - 400) % 4 === 0 ? 230 : 90) : plane === 'cloud' ? Math.round(v * 2.55) : v === 1 && (x + 400) % 4 < 2 ? 230 : 0;
      if (pixels[x * 4 + 3] !== alpha) return false;
    }
  }
  return map.layers.get('weather-cloud')?.layout.visibility === 'visible';
}
function windPixels() {
  const canvas = app.querySelector('[data-wind-layer]');
  if (!canvas || !canvas.width || !canvas.height) return false;
  const pixels = canvas.getContext('2d').getImageData(0, 0, canvas.width, canvas.height).data;
  return pixels.some((value, index) => index % 4 === 3 && value > 0);
}
async function waitReady(index) {
  const start = performance.now();
  while (performance.now() - start < 5000) {
    if (controls.clock.state.status === 'ready' && app.querySelector('#valid-time').textContent === formatTime(index) && pixelMatches(index) && (!expanded || (windPixels() && Number(app.querySelector('[data-wind-layer]')?.dataset.vectors) > 0 && app.querySelector('[data-wind-status]')?.textContent.includes(contract.frames[index].valid_utc)))) return;
    await pause(1);
  }
  throw Error(`Text/pixels did not commit frame ${index}: ${controls.clock.state.status}`);
}
function input(index) { const el = app.querySelector('#seek'); el.value = String(index); el.dispatchEvent(new Event('input', { bubbles: true })); }
await mount();
window.bench = {
  async seeks() {
    const samples = []; let peak = 0;
    for (let n = 0; n < 110; n++) {
      const index = 7 - n % 2;
      await pause(10); // let adjacent prefetch finish; retained cache is the warm workload
      peak = Math.max(peak, cacheBytes(controls.clock));
      const start = performance.now(); input(index);
      let error = null;
      try { await waitReady(index); } catch (e) { error = String(e); }
      const ms = performance.now() - start;
      peak = Math.max(peak, cacheBytes(controls.clock));
      samples.push({ index, ms, error });
    }
    return { samples, peakDecodedBytes: peak + (expanded ? 2 * (262144 + 327680) : 0), windDecodedBytes: expanded ? 2 * (262144 + 327680) : 0, rasterCanvasBytes: 2 * 1024 * 1024 * 4 };
  },
  async stale() {
    const native = window.fetch.bind(window); let delayed = 0;
    window.fetch = async (url, options) => {
      if (String(url).endsWith('/frames/15')) { delayed++; await pause(1000); return native(url, { ...options, signal: undefined }); }
      return native(url, options);
    };
    // The controller captured fetch at construction; replace its runtime fetch seam.
    const old = controls.clock.fetcher; controls.clock.fetcher = window.fetch;
    const commits = []; const off = controls.subscribe(s => { if (s.status === 'ready') commits.push(s.displayed?.index); });
    const start = performance.now(); input(15); await pause(20); input(6); await waitReady(6); await pause(1100);
    const result = { delayedRequests: delayed, elapsedMs: performance.now() - start, commits, staleCommitted: commits.includes(15), finalStatus: controls.clock.state.status, textAndPixelsMatch: pixelMatches(6) && app.querySelector('#valid-time').textContent === formatTime(6) };
    off(); window.fetch = native; controls.clock.fetcher = old; return result;
  },
  async cleanup() {
    const results = [];
    // Exercise real renderer/controller ownership independently of the non-disposable shell.
    for (let n = 0; n < 20; n++) {
      const m = new MapStub(), c = new FrameController(contract), r = new WeatherRenderer(m);
      c.setRenderer(r);
      const start = performance.now();
      while (c.state.status !== 'ready' && performance.now() - start < 5000) await pause(5);
      const ready = c.state.status === 'ready'; c.play();
      c.dispose(); r.dispose();
      if (expanded) { runtime.dispose(); runtime = null; }
      await pause(30);
      results.push({ ready, cache: cacheBytes(c), sources: m.sources.size, layers: m.layers.size, listeners: [...m.listeners.values()].reduce((a, s) => a + s.size, 0), animationLoops: loops.size });
      if (expanded) await mount(true);
    }
    runtime?.dispose(); controls.clock.dispose();
    await pause(1100);
    const leaked = new Map(Array.from({ length: 65 }, (_, i) => [i, { cloud: new Float64Array(65536), fog: new Float64Array(65536) }]));
    const leakBytes = cacheBytes({ cache: leaked }); leaked.clear();
    return { cycles: results, afterDrainAnimationLoops: loops.size, deliberateLeakBytes: leakBytes, deliberateLeakFlagged: leakBytes > 64 * 1024 * 1024 };
  },
};
