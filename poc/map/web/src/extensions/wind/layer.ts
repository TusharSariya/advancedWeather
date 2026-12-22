import type { ExtensionContext } from '../api';
import { FieldsClient, frameForUTC, cellForCoordinate, sampleRaster } from '../fields/client';
import { advance, vector } from './model';
type Raster = Awaited<ReturnType<FieldsClient['raster']>>;
/** Reusable mount for stack consumers. No work occurs until mounted. */
export function mountWind(context: ExtensionContext, status: (message: string) => void) {
  const canvas = document.createElement('canvas');
  canvas.dataset.windLayer = '';
  canvas.style.cssText = 'position:absolute;inset:0;pointer-events:none;width:100%;height:100%';
  canvas.setAttribute('aria-hidden', 'true');
  const client = new FieldsClient();
  let rasters: [Raster, Raster] | undefined, request: AbortController | undefined;
  let sequence = 0, raf = 0, phase = 0, last = 0, animated = false, disposed = false;
  let map: ReturnType<ExtensionContext['basemap']['getMap']>;
  const clear = () => { cancelAnimationFrame(raf); raf = 0; phase = 0; last = 0; canvas.getContext('2d')?.clearRect(0, 0, canvas.width, canvas.height); };
  function draw(now = 0) {
    if (disposed) return;
    const next = context.basemap.getMap();
    if (next !== map) {
      map?.off('move', reset); map?.off('resize', reset); canvas.remove(); map = next;
      map?.getCanvasContainer().append(canvas); map?.on('move', reset); map?.on('resize', reset);
    }
    if (!map) { clear(); status('Rendering unavailable; wind data is separate.'); return; }
    const ctx = canvas.getContext('2d');
    if (!ctx) { status('Canvas rendering unavailable.'); return; }
    canvas.width = map.getCanvas().clientWidth; canvas.height = map.getCanvas().clientHeight;
    if (!rasters) return;
    if (last && animated) phase = (phase + Math.min((now-last)/1000, .1)) % 3;
    last = now;
    ctx.strokeStyle = '#ffe9a3'; ctx.fillStyle = '#ffe9a3'; ctx.lineWidth = 2;
    let count = 0;
    for (let y = 24; y < canvas.height; y += 48) for (let x = 24; x < canvas.width; x += 48) {
      const origin = map.unproject([x,y]); const cell = cellForCoordinate(origin.lng, origin.lat);
      if (!cell) continue;
      const v = vector(sampleRaster(rasters[0], ...cell), sampleRaster(rasters[1], ...cell));
      if (!v) continue;
      count++;
      const destination = map.project(advance(origin.lng, origin.lat, v.east, v.north, 1));
      const dx = destination.x-x, dy = destination.y-y, length = Math.hypot(dx,dy);
      if (!length) { ctx.beginPath(); ctx.arc(x,y,2,0,Math.PI*2); ctx.fill(); continue; }
      const angle = Math.atan2(dy,dx), size = Math.min(20, Math.max(8,length));
      ctx.beginPath(); ctx.moveTo(x,y); ctx.lineTo(x+Math.cos(angle)*size,y+Math.sin(angle)*size);
      for (const offset of [-.55,.55]) { ctx.moveTo(x+Math.cos(angle)*size,y+Math.sin(angle)*size); ctx.lineTo(x+Math.cos(angle)*size-6*Math.cos(angle+offset),y+Math.sin(angle)*size-6*Math.sin(angle+offset)); }
      ctx.stroke();
      if (animated) { ctx.beginPath(); ctx.arc(x+dx*phase,y+dy*phase,2.5,0,Math.PI*2); ctx.fill(); }
    }
    canvas.dataset.vectors = String(count);
    canvas.dataset.mode = animated ? 'animated' : 'static';
    if (animated) raf = requestAnimationFrame(draw);
  }
  function reset() { clear(); draw(); }
  const mapstate = () => reset();
  context.app.addEventListener('mapstate', mapstate);
  const unsubscribe = context.subscribe(async selection => {
    const current = ++sequence; request?.abort(); request = new AbortController(); rasters = undefined; clear(); canvas.dataset.vectors = '0';
    status('Loading simulated wind…');
    try {
      const scenario = selection.scenario === 'coastal-band-01' || selection.scenario === 'A' ? 'A' : selection.scenario === 'B' ? 'B' : null;
      if (!scenario || !selection.validUTC) throw Error('Unsupported scenario or unavailable active time');
      const frame = frameForUTC(selection.validUTC);
      const data = await Promise.all([client.raster(scenario,frame,'wind_east',0,request.signal),client.raster(scenario,frame,'wind_north',0,request.signal)]);
      if (disposed || current !== sequence) return;
      rasters = data;
      const cell = selection.site === 'st-johns' ? [234,198] : selection.site === 'whitbourne' ? [209,204] : null;
      const v = cell ? vector(sampleRaster(data[0],cell[0],cell[1]),sampleRaster(data[1],cell[0],cell[1])) : null;
      status(`${selection.validUTC} · ${selection.site ?? 'No site'}: ${v ? `${v.speed.toFixed(1)} m/s · ${v.movement}` : 'Unknown site wind'} · Simulated; release and availability unknown.`);
      reset();
    } catch (error) { if (!disposed && current === sequence) status(`Wind data unavailable: ${error instanceof Error ? error.message : 'unknown error'}`); }
  });
  return {
    setAnimated(value: boolean) { animated = value; reset(); },
    dispose() { disposed = true; sequence++; request?.abort(); unsubscribe(); clear(); map?.off('move',reset); map?.off('resize',reset); context.app.removeEventListener('mapstate',mapstate); canvas.remove(); },
  };
}
