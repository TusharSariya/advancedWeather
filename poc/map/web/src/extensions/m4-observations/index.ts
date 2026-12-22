import { Marker } from 'maplibre-gl';
import type { Extension } from '../api';
import { providerClock } from '../m3-clock/model';
import './style.css';
export default {
 id:'m4-observations',version:1,activate(context){
 return context.panel({id:'m4-observations',title:'Station evidence',group:'Weather',mount(host){
 const root=document.createElement('section');root.className='station-evidence';
 root.innerHTML='<h2>ECCC station history</h2><p>Retained airport observations near the two towns.</p><label>Reference time UTC<input aria-label="Station reference time UTC" type="datetime-local" value="2026-12-23T01:00"></label><button>Inspect station archive</button><div role="status" aria-live="polite"></div><div data-record></div><p>History chart unavailable. The local API exposes one latest record. Earlier hourly values require a qualified history interface.</p>';
 host.append(root);
 const input=root.querySelector('input')!,status=root.querySelector('[role=status]')!,record=root.querySelector('[data-record]')!;
 let abort:AbortController|undefined,generation=0,marker:Marker|undefined;
 const clear=()=>{marker?.remove();marker=undefined;record.replaceChildren();};
 const line=(text:string)=>{const p=document.createElement('p');p.textContent=text;record.append(p);};
 async function read(){const token=++generation;abort?.abort();abort=new AbortController();clear();status.textContent='Reading retained station…';
 try {const cutoff=new Date(input.value+'Z').toISOString();const response=await fetch('/api/extensions/v1/m4_observations/archive?'+new URLSearchParams({cutoffUtc:cutoff}),{signal:abort.signal});if(!response.ok)throw Error();const data=await response.json();if(token!==generation)return;
 const s=data.stations?.[0];if(data.version!==1||!s||![s.latitude,s.longitude].every(Number.isFinite)||!Number.isFinite(Date.parse(s.validUtc))||!Number.isFinite(Date.parse(s.fullReceiptUtc)))throw Error();
 if(Date.parse(s.fullReceiptUtc)>Date.parse(cutoff)){status.textContent='Unavailable at this reference time. The archive arrived later. No decision evidence is shown.';return;}
 status.textContent='Historical station record · validation only';line(data.attribution);
 const heading=document.createElement('h3');heading.textContent='Station '+s.station;record.append(heading);
 line(`${s.temperatureC ?? 'Unknown'} °C · visibility ${s.visibilityKm ?? 'unknown'} km`);
 line(`Observed ${new Date(s.validUtc).toLocaleString('en-CA',{timeZone:'America/St_Johns'})} America/St_Johns · ${s.validUtc}`);
 line(`Age at selected time ${Math.round((Date.parse(cutoff)-Date.parse(s.validUtc))/3600000)} hours · ${s.status}`);
 line(`Original receipt ${s.fullReceiptUtc}. Initialization and provider release unknown.`);
 line(`St. John’s ${s.distanceKm['st-johns']} km · Whitbourne ${s.distanceKm.whitbourne} km. Sensor height unknown.`);
 line(`Native flags ${JSON.stringify(s.nativeFlags)}. Blank flags leave independent quality unverified.`);
 line('This airport record cannot establish conditions at either town.');
 const map=context.basemap.getMap();if(map){const button=document.createElement('button');button.className='station-marker';button.textContent='CYYT';button.setAttribute('aria-label','Inspect ECCC station 8403505');button.onclick=()=>{heading.tabIndex=-1;heading.focus();};marker=new Marker({element:button}).setLngLat([s.longitude,s.latitude]).addTo(map);}else line('Map unavailable. Station coordinates '+s.latitude+', '+s.longitude+'.');
 }catch{if(token===generation&&!abort?.signal.aborted){clear();status.textContent='Local station evidence unavailable. No replacement was fetched.';}}}
 root.querySelector('button')!.onclick=()=>void read();input.onchange=()=>void read();
 const off=providerClock.subscribe(s=>{if(s.validUtc){input.value=s.validUtc.slice(0,16);void read();}});
 if(!providerClock.state)void read();
 const mapChanged=()=>void read();context.app.addEventListener('mapstate',mapChanged);
 return ()=>{generation++;abort?.abort();off();context.app.removeEventListener('mapstate',mapChanged);clear();root.remove();};
 }});}
} satisfies Extension;
