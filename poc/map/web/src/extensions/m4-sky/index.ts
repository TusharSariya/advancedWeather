import type { Extension } from '../api';
import './style.css';
import { providerClock } from '../m3-clock/model';
export default {
  id: 'm4-sky', version: 1,
  activate(context) {
    return context.panel({ id: 'm4-sky', title: 'Dated sky geometry', group: 'M4', mount(host) {
      host.classList.add('m4-sky');
      host.innerHTML = `<button type="button" data-catalogue>Back to source catalogue</button><h2>Dated sky geometry</h2><p>Retained calculated positions · NASA/JPL Horizons. No live requests.</p>
      <label>Date and time (UTC)<input type="datetime-local" step="1800" value="2027-01-10T00:00"></label>
      <button type="button" data-m3>M3 reference time</button><button type="button" data-track>Retained track start</button>
      <label>Target<select data-target><option value="jupiter">Jupiter</option><option value="sun">Sun</option><option value="moon">Moon</option></select></label><label>Selected site<select data-site><option value="st-johns">St. John’s</option><option value="whitbourne">Whitbourne</option></select></label><button data-active>Use forecast time</button><div data-plot></div><p data-local></p><div data-results aria-live="polite"></div>
      <details data-reference><summary>Reference frame and time provenance</summary>
      <p>Retained target positions are NASA/JPL Horizons calculations. Angles are apparent topocentric azimuth and elevation. Azimuth runs clockwise from true north; elevation uses the mathematical local horizon. AIRLESS excludes atmospheric refraction. The assumed ellipsoid height is 50 m at both illustrative sites. Terrain clearance and visibility are unknown.</p>
      <p>The selected instant is UTC. Its local display uses America/St_Johns, including the applicable daylight-saving offset. Changing the display timezone does not change the angles. Exact source samples are retained without interpolation. The source receipt shown with each result is separate from valid time; release and first availability are unknown. Forecast initialization does not apply to these ephemerides.</p>
      <p>The retained source documents Earth orientation in its Horizons response. Independent IERS precision is unknown. This panel applies no live Earth-orientation corrections and fetches no IERS table. A selected instant outside retained coverage remains unavailable when these details are open.</p>
      <a href="https://ssd.jpl.nasa.gov/horizons/manual.html">Official Horizons reference manual</a>
      </details>
      <p>Sun and Moon have hourly samples for Dec 23, 2026 00–03 UTC. Eclipses, showers, minor planets, occultations, Gaia/SIMBAD targets and satellite elements: unavailable. No qualified retained samples; stale elements cannot establish current positions.</p>
      <p>Airless topocentric angles; true north clockwise. Assumed ellipsoid height 50 m. No terrain, visibility or probability claim. Jupiter uses half-hour samples; Sun and Moon use hourly samples. No interpolation.</p>
      <a href="https://github.com/TusharSariya/advancedWeather/blob/acaae221c1fb9b458aac3ce97b2600dd625a6e80/docs/experiments/18-jupiter-track/README.md">Dated source and comparison evidence (#18)</a>
      <a href="https://ssd.jpl.nasa.gov/horizons/manual.html">Horizons reference manual</a>`;
      host.querySelector<HTMLButtonElement>('[data-catalogue]')!.onclick=()=>context.openPanel('m4-api');
      const input = host.querySelector('input')!;
      const target=host.querySelector<HTMLSelectElement>('[data-target]')!, site=host.querySelector<HTMLSelectElement>('[data-site]')!, plot=host.querySelector<HTMLElement>('[data-plot]')!;
      let generation = 0;
      let controller: AbortController | undefined;
      async function render() {
        const current = ++generation;
        plot.replaceChildren();
        controller?.abort(); controller = new AbortController();
        const results = host.querySelector<HTMLElement>('[data-results]')!;
        if (!input.value) { results.textContent = 'Select a valid UTC date and time.'; return; }
        const date=new Date(input.value+'Z');
        if(!Number.isFinite(date.getTime())) {results.textContent='Select a valid UTC date and time.';return;}
        const valid = date.toISOString();
        host.querySelector('[data-local]')!.textContent = new Intl.DateTimeFormat('en-CA', {timeZone: 'America/St_Johns', dateStyle: 'medium', timeStyle: 'long'}).format(new Date(valid)) + ' · America/St_Johns';
        results.textContent = 'Loading retained samples…';
        try {
          const rows = await Promise.all(['st-johns','whitbourne'].map(async site => {
            const response = await fetch(`/api/extensions/v1/m4_sky/sample?site=${site}&validUTC=${encodeURIComponent(valid)}&target=${target.value}`, {signal: controller!.signal});
            if (!response.ok) throw Error('Retained input unavailable');
            return {site, ...await response.json()};
          }));
          if (current !== generation) return;
          for(const row of rows) if(row.record && (!Number.isFinite(row.record.azimuthDeg)||!Number.isFinite(row.record.altitudeDeg)||Date.parse(row.record.validUTC)!==Date.parse(valid))) throw Error('Invalid sample');
          const selected=rows.find(r=>r.site===site.value)?.record;
          if(selected){
            const ns='http://www.w3.org/2000/svg',svg=document.createElementNS(ns,'svg');svg.setAttribute('viewBox','0 0 320 200');svg.setAttribute('role','img');svg.setAttribute('aria-label','Selected target azimuth and elevation');
            const node=(tag:string,attrs:Record<string,string>,text='')=>{const n=document.createElementNS(ns,tag);for(const [k,v]of Object.entries(attrs))n.setAttribute(k,v);n.textContent=text;svg.append(n);};
            node('rect',{x:'0',y:'0',width:'320',height:'200',fill:'#19353e',rx:'12'});
            for(const [az,label]of [[0,'N'],[90,'E'],[180,'S'],[270,'W'],[360,'N']] as const)node('text',{x:String(20+az/360*280),y:'184',fill:'#bfd0d8','text-anchor':'middle'},label);
            node('line',{x1:'20',x2:'300',y1:'95',y2:'95',stroke:'#7895a2'});
            node('text',{x:'20',y:'18',fill:'#bfd0d8'},'Altitude 90°');
            node('text',{x:'20',y:'90',fill:'#bfd0d8'},'Geometric horizon 0°');
            node('circle',{cx:String(20+selected.azimuthDeg/360*280),cy:String(95-selected.altitudeDeg/90*70),r:'6',fill:'#edcf83'});
            plot.append(svg);
          }
          results.replaceChildren(...rows.map(row => {
            const p = document.createElement('p');
            const r = row.record;
            p.textContent = `${row.site}: ` + (r ? `${target.value[0].toUpperCase()+target.value.slice(1)} azimuth ${r.azimuthDeg.toFixed(3)}°, elevation ${r.altitudeDeg.toFixed(3)}°. UTC ${r.validUTC}. Source receipt ${r.receivedUTC}; release and first availability unknown. Horizons ${r.sourceVersion}, ${r.model}. Cache ${row.cacheHit ? 'reused' : 'local import'}.` : `Unavailable: ${row.reason}.`);
            return p;
          }));
        } catch { if (current === generation) results.textContent = 'Retained geometry unavailable. No remote fallback.'; }
      }
      input.onchange = render;
      target.onchange=render;
      site.onchange=()=>{void render();};
      host.querySelector<HTMLButtonElement>('[data-active]')!.onclick=()=>{const t=providerClock.state?.validUtc;if(t){input.value=t.slice(0,16);void render();}};
      const stop=context.subscribe(s=>{if(s.site&&['st-johns','whitbourne'].includes(s.site)&&s.site!==site.value){site.value=s.site;void render();}});
      host.querySelector<HTMLButtonElement>('[data-m3]')!.onclick = () => {input.value = '2026-12-23T01:00'; void render();};
      host.querySelector<HTMLButtonElement>('[data-track]')!.onclick = () => {input.value = '2027-01-10T00:00'; void render();};
      void render();
      return () => {generation++; stop(); controller?.abort(); host.classList.remove('m4-sky');};
    }});
  }
} satisfies Extension;
