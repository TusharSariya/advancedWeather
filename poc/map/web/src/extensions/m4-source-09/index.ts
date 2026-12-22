import type { Extension } from '../api';
import { local, providerClock } from '../m3-clock/model';

export default {
  id: 'm4-source-09', version: 1,
  activate(context) {
    return context.panel({id: 'm4-source-09', title: 'SatWeave historical imagery', group: 'Replay', mount(host) {
      const view = document.createElement('section');
      view.setAttribute('aria-label', 'SatWeave archive inspector');
      view.style.cssText = 'overflow-wrap:anywhere;line-height:1.6;min-width:0';
      const add = (tag:string, text:string) => {const e=document.createElement(tag);e.textContent=text;view.append(e);return e;};
      add('h2','SatWeave · historical imagery');
      add('p','Choose an archive request. These controls do not download data or change the live forecast time.');
      add('p','Documented archive: 2016–2025, half-hour cadence. The 2026 onward hourly product is separate; no intermediate samples are inferred.');
      const control = (title:string, input:HTMLInputElement) => {
        const label=document.createElement('label');label.textContent=title;
        input.setAttribute('aria-label',title);input.className='kit-control';
        input.style.cssText='display:block;width:100%;min-width:0;min-height:44px;box-sizing:border-box;margin:4px 0 12px';
        label.append(input);view.append(label);return input;
      };
      const date=control('Archive date (UTC)',document.createElement('input'));
      date.type='date';
      const band=control('Named band',document.createElement('input'));
      band.type='text';band.value='mosaic_11200_nm';band.maxLength=80;
      add('p','Example band name from the local contract: mosaic_11200_nm (brightness temperature, K). Other named bands require their own retained units; reflectance and temperature are not interchangeable.');
      const time=control('Archive half-hour (UTC)',document.createElement('input'));
      time.type='range';time.min='0';time.max='47';time.step='1';time.value='0';
      const requested=add('p','');
      const status=add('p','');status.setAttribute('role','status');status.style.cssText='border-left:3px solid var(--kit-accent,#edcf83);padding:12px;background:var(--kit-surface,#19353e)';
      const site=add('p','');
      add('h3','Composite and native observation');
      add('p','SatWeave value: unavailable. Cell, grid coordinates, units, version, composite method, quality mask and uncertainty: unavailable without a qualified record. Native array axes are time, descending latitude and east-positive longitude; no cell is inferred from the town position.');
      add('p','SatWeave valid observation time, publication, receipt and age: unavailable. The selected request is not evidence of an observation or historical availability.');
      add('p','Native GOES comparison: unavailable. Its observation timestamp must remain separate from the SatWeave composite timestamp. No current motion or independent forecast skill is inferred.');
      const forecast=add('p','Forecast time: no retained forecast selected.');
      add('h3','What is needed');
      add('p','Source readiness #466 must provide an eligible local cache record with named band, grid, units, version, composite method, mask, receipt and provenance, plus a separately timestamped native GOES observation for an overlapping comparison. No retained SatWeave reader is connected to this view yet.');
      const back=add('button','Back to source catalogue') as HTMLButtonElement;
      back.className='kit-control';back.style.minHeight='44px';back.onclick=()=>context.openPanel('m4-api');
      function render() {
        const slot=Number(time.value), hour=String(Math.floor(slot/2)).padStart(2,'0'), minute=slot%2?'30':'00';
        time.setAttribute('aria-valuetext',`${hour}:${minute} UTC`);
        const utc=date.value ? `${date.value}T${hour}:${minute}:00Z` : '';
        requested.textContent=utc && Number.isFinite(Date.parse(utc)) ? `Request: ${utc} · ${local(utc)} (America/St_Johns) · band ${band.value || 'not selected'}.` : `Request time: choose a date · ${hour}:${minute} UTC.`;
        status.textContent=!date.value ? 'Choose an archive date to inspect coverage.' : date.value < '2016-01-01' || date.value > '2025-12-31' ? 'Gap: outside the documented 2016–2025 half-hour archive. Hourly products are not substituted.' : !/^mosaic_\d+_nm$/.test(band.value) ? 'Unavailable: enter a native named band such as mosaic_11200_nm. Band support must be verified against a retained record.' : 'Unavailable: no qualified SatWeave archive record is connected. Requested coverage and band are unverified; no value or imagery can be displayed.';
      }
      date.oninput=band.oninput=time.oninput=render;
      const offSite=context.subscribe(s=>{site.textContent=`Selected site: ${s.site === 'st-johns' ? 'St. John’s' : s.site === 'whitbourne' ? 'Whitbourne' : 'choose St. John’s or Whitbourne on the map'}. No matching archive cell verified.`;});
      const offClock=providerClock.subscribe(s=>{forecast.textContent=`Separate forecast valid time: ${s.validUtc ? `${s.validUtc} · ${local(s.validUtc)}` : 'unavailable'}. Archive controls never move this clock.`;});
      render();host.append(view);
      return ()=>{offSite();offClock();date.oninput=band.oninput=time.oninput=null;back.onclick=null;view.remove();};
    }});
  }
} satisfies Extension;
