import type {Extension} from '../api';
import {Marker} from 'maplibre-gl';
import {providerClock,local} from '../m3-clock/model';
export default {id:'m4-source-26',version:1,activate(context){
return context.panel({id:'m4-source-26',title:'St. John’s magnetometer',group:'Aurora',mount(host){
 const root=document.createElement('section');root.style.cssText='overflow-wrap:anywhere;line-height:1.6';
 root.innerHTML=`<h2>STJ magnetic context</h2><p>NRCan St. John’s observatory · documented station location 47.595° N, 52.677° W. Station metadata reviewed December 21, 2026.</p>
 <label>Magnetic series<select data-series><option>Observed components</option><option>Hourly review</option><option>Forecast</option></select></label>
 <label>Comparison town<select data-site><option value="st-johns">St. John’s</option><option value="whitbourne">Whitbourne</option></select></label>
 <p data-distance></p><p data-clock></p><p data-role></p><p role="status">Readings unavailable. No qualified native STJ payload is retained.</p>
 <p>Measured components, units, sample cadence, calibration, quality, receipt, age and uncertainty remain unknown. The documented minute channels are UFX, UFY, UFZ and UFF. No trace can be drawn from station metadata alone.</p>
 <p>Retain permitted waveform data with station response metadata and complete receipt, or a verified hourly archive record. Keep outages visible. Magnetic disturbance alone cannot establish an aurora sighting.</p>
 <button data-fit>Locate STJ metadata</button><button data-back>Back to source catalogue</button>`;
 for(const el of root.querySelectorAll<HTMLElement>('select,button'))el.style.cssText='display:block;min-height:44px;max-width:100%;margin:8px 0';
 const series=root.querySelector<HTMLSelectElement>('[data-series]')!,site=root.querySelector<HTMLSelectElement>('[data-site]')!;
 const render=()=>{
 const [lat,lon]=site.value==='whitbourne'?[47.42,-53.55]:[47.56,-52.71],rad=Math.PI/180;
 const a=Math.sin((lat-47.595)*rad/2)**2+Math.cos(lat*rad)*Math.cos(47.595*rad)*Math.sin((lon+52.677)*rad/2)**2;
 root.querySelector('[data-distance]')!.textContent='Approximate straight-line distance from town anchor '+(6371*2*Math.atan2(Math.sqrt(a),Math.sqrt(1-a))).toFixed(1)+' km. This does not establish observing coverage.';
 root.querySelector('[data-role]')!.textContent=series.selectedIndex===0?'Observed series requires measurement time and calibrated physical units.':series.selectedIndex===1?'Hourly review requires its own UTC interval. Hour 01 covers 00–01 UTC.':'Forecast requires issue time and validity separately. No forecast is retained.';
 };
 const off=context.subscribe(s=>{if(s.site==='st-johns'||s.site==='whitbourne')site.value=s.site;render();});
 site.onchange=()=>{context.select({site:site.value});render();};series.onchange=render;
 const clock=providerClock.subscribe(s=>{root.querySelector('[data-clock]')!.textContent=s.validUtc?'Map forecast reference '+s.validUtc+' · '+local(s.validUtc)+'. STJ measurement time is unavailable.':'Map forecast hour unavailable.';});
 let marker:Marker|undefined;
 const draw=()=>{marker?.remove();const map=context.basemap.getMap();if(!map)return;const b=document.createElement('button');b.textContent='STJ · metadata only';b.style.cssText='z-index:3;min-height:44px;background:#19353e;color:white;border:2px solid #edcf83;border-radius:8px';b.onclick=()=>series.focus();marker=new Marker({element:b}).setLngLat([-52.677,47.595]).addTo(map);};
 context.app.addEventListener('mapstate',draw);draw();
 root.querySelector<HTMLButtonElement>('[data-fit]')!.onclick=()=>context.basemap.getMap()?.flyTo({center:[-52.677,47.595],zoom:9,duration:0});
 root.querySelector<HTMLButtonElement>('[data-back]')!.onclick=()=>context.openPanel('m4-api');host.append(root);
 return()=>{off();clock();marker?.remove();context.app.removeEventListener('mapstate',draw);root.remove();};
}});
}} satisfies Extension;
