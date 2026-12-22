import {camsPanel} from './cams';
import type { Extension } from '../api';
import { Marker } from 'maplibre-gl';
import { providerClock } from '../m3-clock/model';
import { sources } from './model';
export default {id:'m4-optics',version:1,activate(context){
 return context.panel({id:'m4-optics',title:'Optical conditions',group:'Trip',mount(host){
 const root=document.createElement('section'); root.style.overflowWrap='anywhere';
 const h=document.createElement('h2'); h.textContent='Optical conditions: source qualification';
 const note=document.createElement('p'); note.textContent='Inspect retained astronomy codes below. Seeing, transparency, cloud and smoke remain separate. Forecast skill unmeasured.';
 const label=document.createElement('label'); label.textContent='Inspect optical source ';
 const select=document.createElement('select'); select.setAttribute('aria-label','Optical source'); select.style.maxWidth='100%';
 for(const s of sources){const o=document.createElement('option');o.value=s.id;o.textContent=s.name;select.append(o);}
 label.append(select);
 const output=document.createElement('div'); output.setAttribute('aria-live','polite');
 const render=()=>{const s=sources.find(s=>s.id===select.value)!;output.replaceChildren();for(const text of [s.status,`Fields: ${s.fields}`,`Vertical support: ${s.level}`,`Units: ${s.unit}`,s.note,s.id==='astronomy'?'Inspect cached initialization, receipt and shared validity below. Release and category interpretation remain unqualified.':'No retained sample: times, quality and freshness unknown.',s.id==='astronomy'?'St. John’s (47.56, −52.71) and Whitbourne (47.42, −53.55): retained reference hour 2026-12-23 01:00 UTC (December 22 21:30 NST). No comparison inferred from cloud.':'No shared optical validity hour qualified for this source.']){const p=document.createElement('p');p.textContent=text;output.append(p);}};
 let rows:any[]=[];let cells:any[]=[];
 const field=document.createElement('select');field.setAttribute('aria-label','Optical map field');
 field.add(new Option('Seeing','SeeingIndex'));field.add(new Option('Transparency','SkyTransparencyIndex'));
 const choose=()=>{const row=rows.find(r=>r.field===field.value);markerData=row?.points??[];cells=row?.cells??[];draw();};
 field.onchange=choose;
 const layer='m4-optics-regional';
 const removeLayer=()=>{const map=context.basemap.getMap();if(map?.getLayer(layer))map.removeLayer(layer);if(map?.getSource(layer))map.removeSource(layer);delete root.dataset.renderedCells;};
 let markers:Marker[]=[];let markerData:{site:string,value:number,index:number,latitude?:number,longitude?:number}[]=[];
 const clear=()=>{rows=[];cells=[];removeLayer();markers.forEach(m=>m.remove());markers=[];markerData=[];};
 const draw=()=>{markers.forEach(m=>m.remove());markers=[];const map=context.basemap.getMap();if(!map)return;removeLayer();if(cells.length&&map.isStyleLoaded()){
 map.addSource(layer,{type:'geojson',data:{type:'FeatureCollection',features:cells.filter(c=>c.value!==null).map(c=>({type:'Feature',properties:{code:c.value},geometry:{type:'Point',coordinates:[c.longitude,c.latitude]}}))}});
 map.addLayer({id:layer,type:'circle',source:layer,paint:{'circle-radius':5,'circle-color':['match',['get','code'],0,'#364b7d',1,'#55a4c4',2,'#92d2be',3,'#d8cb78',4,'#de9361',5,'#bf638b','#888888']}});
 root.dataset.renderedCells=String(cells.filter(c=>c.value!==null).length);
 }for(const point of markerData){const town=point.site==='St. John’s';const b=document.createElement('button');b.textContent=point.site+(field.value==='SeeingIndex'?' · seeing code ':' · transparency code ')+point.value;b.setAttribute('aria-label',b.textContent);b.style.cssText='z-index:3;background:#193d48;color:white;border:2px solid #9dffe1;border-radius:8px;padding:8px;min-height:44px';b.onclick=()=>{context.select({site:town?'st-johns':'whitbourne'});evidence.tabIndex=-1;evidence.focus();};markers.push(new Marker({element:b}).setLngLat(point.latitude!==undefined&&point.longitude!==undefined?[point.longitude,point.latitude]:town?[-52.71,47.56]:[-53.55,47.42]).addTo(map));}};
 context.app.addEventListener('mapstate',draw);
 let observed:ReturnType<typeof context.basemap.getMap>;const bind=()=>{const m=context.basemap.getMap();if(m!==observed){observed?.off('style.load',draw);observed=m;m?.on('style.load',draw);}};bind();
 let generation=0;const button=document.createElement('button');button.textContent='Read retained astronomy evidence';
 const evidence=document.createElement('div');evidence.setAttribute('aria-live','polite');const abort=new AbortController();
 select.onchange=()=>{generation++;clear();evidence.replaceChildren();button.hidden=select.value!=='astronomy';output.hidden=false;render();};
 button.onclick=async()=>{const token=++generation;clear();if(providerClock.state?.validUtc!=='2026-12-23T01:00:00Z'){evidence.textContent='Astronomy unavailable at the selected hour. Choose December 22 at 21:30 NST.';return;}evidence.textContent='Reading local cache…';try{const response=await fetch('/api/extensions/v1/m4_optics/evidence',{signal:abort.signal});if(!response.ok)throw Error();const data=await response.json();if(token!==generation||select.value!=='astronomy'||abort.signal.aborted)return;if(!Array.isArray(data.rows)||data.rows.length!==2||data.rows.some((r:any)=>r.valid!=='2026-12-23T01:00:00Z'||!Array.isArray(r.points)||r.points.length!==2||r.points.some((p:any)=>!['St. John’s','Whitbourne'].includes(p.site)||!Number.isInteger(p.value)||p.value<0||p.value>5||!Number.isInteger(p.index))))throw Error();if(new Set(data.rows.map((r:any)=>r.field)).size!==2||data.rows.some((r:any)=>!['SeeingIndex','SkyTransparencyIndex'].includes(r.field)))throw Error();
 const valid=(p:any,optional=false)=>Number.isInteger(p.index)&&p.index>=0&&(p.value===null||Number.isInteger(p.value)&&p.value>=0&&p.value<=5)&&(optional&&p.latitude===undefined&&p.longitude===undefined||Number.isFinite(p.latitude)&&Math.abs(p.latitude)<=90&&Number.isFinite(p.longitude)&&Math.abs(p.longitude)<=180);
 if(data.rows.some((r:any)=>r.points.some((p:any)=>!valid(p,true))||r.cells!==undefined&&(!Array.isArray(r.cells)||r.cells.length>1000||r.cells.some((p:any)=>!valid(p)))))throw Error();
 rows=data.rows;choose();evidence.replaceChildren();const add=(text:string)=>{const p=document.createElement('p');p.textContent=text;evidence.append(p);};if(select.value==='astronomy')output.hidden=true;add(data.attribution);add(data.rows[0].cells?.length?'Native cell centers. Code colors 0 blue, 1 cyan, 2 green, 3 yellow, 4 orange, 5 purple. Category meanings unqualified.':'Legacy town markers. Regional projection unavailable.');add('Historical raw categorical evidence. No calibrated seeing quality or physical units inferred. Provider release unknown.');for(const row of data.rows){add(`${row.field} · ${row.parameter} · ${row.level} · ${row.units}`);add(`Initialization ${row.initialization}; complete receipt ${row.receipt}; valid ${new Date(row.valid).toLocaleString('en-CA',{timeZone:'America/St_Johns'})} America/St_Johns`);for(const point of row.points)add(`${point.site}: raw code ${point.value} (native cell ${point.index})`);}}catch{if(!abort.signal.aborted&&token===generation&&select.value==='astronomy')evidence.textContent='Retained astronomy missing, expired or unqualified. No provider refresh performed.';}};
 for(const c of [select,field,button])c.style.cssText='width:100%;min-height:44px;margin:8px 0';
 const off=providerClock.subscribe(()=>{generation++;clear();evidence.textContent='Selected hour changed. Read astronomy evidence for this hour.';});
 root.append(h,note,label,output,field,button,evidence);host.append(root);const closeCams=camsPanel(host,context);render();return()=>{closeCams();generation++;abort.abort();off();observed?.off('style.load',draw);clear();context.app.removeEventListener('mapstate',draw);root.remove();};
 }});
}} satisfies Extension;
