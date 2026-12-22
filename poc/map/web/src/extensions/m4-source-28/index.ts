import type {Extension} from '../api';
import {providerClock,local} from '../m3-clock/model';
export default {id:'m4-source-28',version:1,activate(context){
return context.panel({id:'m4-source-28',title:'Observatory camera coverage',group:'Aurora',mount(host){
 const root=document.createElement('section');root.style.cssText='line-height:1.6;overflow-wrap:anywhere';
 const add=(tag:string,text:string)=>{const e=document.createElement(tag);e.textContent=text;root.append(e);return e;};
 add('h2','SRS observatory coverage');
 add('p','University of Calgary optical archive. No eligible station inventory, image or calibration is retained locally.');
 const label=add('label','Inspect coverage for '),site=document.createElement('select');site.setAttribute('aria-label','Camera comparison site');site.className='kit-control';site.style.minHeight='44px';
 site.add(new Option('St. John’s','st-johns'));site.add(new Option('Whitbourne','whitbourne'));label.append(site);
 const station=add('button','No eligible observatory') as HTMLButtonElement;station.disabled=true;station.className='kit-control';
 const status=add('p','');status.setAttribute('role','status');
 const render=()=>{status.textContent='Coverage unknown for '+(site.value==='whitbourne'?'Whitbourne':'St. John’s')+'. Sky direction and observing outcome are withheld.';};
 site.onchange=()=>{context.select({site:site.value});render();};
 const off=context.subscribe(s=>{if(s.site==='st-johns'||s.site==='whitbourne')site.value=s.site;render();});
 const clock=add('p','');const offClock=providerClock.subscribe(s=>{clock.textContent=s.validUtc&&Number.isFinite(Date.parse(s.validUtc))?'Forecast reference '+s.validUtc+' · '+local(s.validUtc)+'. Camera exposure time remains unknown.':'Forecast time unavailable. Camera exposure time remains unknown.';});
 add('h3','Coverage requirements');
 const conditions=add('label','Inspect evidence requirement '),select=document.createElement('select');select.setAttribute('aria-label','Camera evidence requirement');select.className='kit-control';select.style.cssText='min-height:44px;max-width:100%';
 for(const value of ['Calibration','Cloud contamination','Image rights'])select.add(new Option(value,value));conditions.append(select);
 const detail=add('p','');const explain=()=>{detail.textContent=select.value==='Calibration'?'Match the station, camera and channel to a dated skymap covering the entire exposure. Field of view and directional coverage remain unknown without that match.':select.value==='Cloud contamination'?'A cloud or moonlight contaminated image cannot establish a clear local sky. Retain quality and mask evidence before assigning an outcome.':'Verify instrument-specific permission for derived display. Restricted imagery stays unavailable. No camera images are requested or displayed.';};
 select.onchange=explain;explain();
 add('p','Station identity, location, field of view, calibration period, exposure, release, receipt, age and measurement units remain unknown. A distant camera cannot confirm local visibility.');
 const back=add('button','Back to source catalogue') as HTMLButtonElement;back.className='kit-control';back.style.minHeight='44px';back.onclick=()=>context.openPanel('m4-api');
 host.append(root);return()=>{off();offClock();root.remove();};
}});}} satisfies Extension;
