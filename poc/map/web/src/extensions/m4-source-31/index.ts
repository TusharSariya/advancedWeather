import type * as GeoJSON from 'geojson';
import type {Extension} from '../api';
import type {Map as TerrainMap} from 'maplibre-gl';
import {textElement as el} from '../kit/primitives';
import {qualified, type Evidence} from './record';

export default {id:'m4-source-31',version:1,activate(context){
return context.panel({id:'m4-source-31',title:'Regional terrain',group:'Site',mount(host){
 const root=el('section','');root.style.cssText='line-height:1.6;overflow-wrap:anywhere';
 root.innerHTML='<h2>MRDEM regional terrain</h2><p>NRCan MRDEM 30 m · static terrain context</p><label>Regional terrain site<select data-site><option value="st-johns">St. John’s</option><option value="whitbourne">Whitbourne</option></select></label><label>Terrain comparison<select data-mode><option>Regional elevation</option><option>Sector profile</option><option>High-resolution transition</option></select></label><label>Regional bearing (degrees true)<input data-bearing type="number" min="0" max="360" step="1" value="0"></label><p data-status role="status"></p><div data-detail></div><button data-zoom disabled>Show regional terrain footprint</button><button data-terrain>Open retained terrain coverage</button><button data-back>Back to source catalogue</button>';
 const site=root.querySelector<HTMLSelectElement>('[data-site]')!,mode=root.querySelector<HTMLSelectElement>('[data-mode]')!,bearing=root.querySelector<HTMLInputElement>('[data-bearing]')!,output=root.querySelector<HTMLDivElement>('[data-detail]')!,zoom=root.querySelector<HTMLButtonElement>('[data-zoom]')!;
 for(const e of root.querySelectorAll<HTMLElement>('select,input,button')){e.classList.add('kit-control');e.style.cssText='display:block;min-height:44px;max-width:100%;margin-bottom:10px';}
 let controller:AbortController|undefined,record:Evidence|undefined,fine:Evidence|undefined,map:TerrainMap|undefined,lastSite='',disposed=false;
 const layer='m4-source-31-cells';
 const clear=()=>{if(map?.getLayer(layer))map.removeLayer(layer);if(map?.getSource(layer))map.removeSource(layer);};
 const draw=()=>{
  clear();const next=context.basemap.getMap();if(next!==map){map?.off('style.load',draw);map=next;map?.on('style.load',draw);}
  if(!record||!map?.isStyleLoaded())return;
  const cells=mode.selectedIndex===1?record.ray:mode.selectedIndex===2?[record.center,...record.ray.filter(c=>c.distanceM===500||c.distanceM===1000)]:[record.center];
  const features:GeoJSON.Feature<GeoJSON.Geometry>[] = cells.filter(c=>c.bounds!==null).map(c=>{const [w,s,e,n]=c.bounds!;return {type:'Feature',properties:{mask:c.mask},geometry:c.geometry??{type:'Polygon',coordinates:[[[w,s],[e,s],[e,n],[w,n],[w,s]]]}};});
  if(fine&&mode.selectedIndex===2){const [w,s,e,n]=fine.coverage;features.push({type:'Feature',properties:{mask:'fine-envelope'},geometry:{type:'Polygon',coordinates:[[[w,s],[e,s],[e,n],[w,n],[w,s]]]}});}
  map.addSource(layer,{type:'geojson',data:{type:'FeatureCollection',features}});
  map.addLayer({id:layer,type:'line',source:layer,paint:{'line-color':['case',['==',['get','mask'],'valid'],'#f2c66d',['==',['get','mask'],'fine-envelope'],'#7dd3fc','#b6bac0'],'line-width':2}});
 };
 function render(){
  output.replaceChildren();if(!record)return;
  const r=record,c=r.center;root.querySelector('[data-status]')!.textContent=`Retained ${r.source} at ${site.selectedOptions[0].text}. Native support ${r.resolutionMetres} m.`;
  output.append(el('p',`Centre elevation: ${c.elevationM===null?'Unavailable ('+c.mask+')':c.elevationM+' m '+r.datum}. Source cell row ${c.row??'unknown'}, column ${c.col??'unknown'}; native source code ${c.sourceCode??'unknown'}.`));
  output.append(el('p',`Native CRS: ${r.crs}. Native cell bounds: ${c.nativeBounds?.join(', ')??'not supplied'}. WGS84 bounding envelope: ${c.bounds?.join(', ')??'unknown'}. Map outlines use transformed native corners when retained; otherwise the bounding envelope.`));
  if(mode.selectedIndex===1){
   output.append(el('h3',`Retained terrain profile at ${r.bearing}° true`),el('p','Distances and elevation use metres. A gap means no qualified cell, never zero elevation. This is a ground profile, not a measured skyline or clearance.'));
   const valid=r.ray.filter(c=>c.elevationM!==null),values=valid.map(c=>c.elevationM!);
   if(valid.length){
    const low=Math.min(...values),high=Math.max(...values),span=Math.max(high-low,1),end=Math.max(...r.ray.map(c=>c.distanceM),1);
    const svg=document.createElementNS('http://www.w3.org/2000/svg','svg');svg.setAttribute('viewBox','0 0 300 140');svg.style.width='100%';svg.setAttribute('role','img');svg.setAttribute('aria-label',`MRDEM ground profile, distance 0 to ${end} metres, elevation ${low} to ${high} metres ${r.datum}. Gaps indicate unavailable cells.`);
    let segment:string[]=[];const flush=()=>{if(segment.length){const line=document.createElementNS(svg.namespaceURI,'polyline');line.setAttribute('points',segment.join(' '));line.setAttribute('fill','none');line.setAttribute('stroke','currentColor');line.setAttribute('stroke-width','2');svg.append(line);segment=[];}};
    for(const cell of r.ray){if(cell.elevationM===null){flush();continue;}segment.push(`${10+cell.distanceM/end*280},${125-(cell.elevationM-low)/span*110}`);}flush();output.append(svg,el('p',`0–${end} m distance; ${low}–${high} m elevation (${r.datum}).`));
   }else output.append(el('p','Sector profile unavailable: no valid retained elevations.'));
   const details=el('details','');details.append(el('summary',`Inspect ${r.ray.length} retained profile samples`));
   for(const p of r.ray)details.append(el('p',`${p.distanceM} m: ${p.elevationM??'unavailable'} ${p.elevationM===null?'':'m'}; ${p.mask}; cell ${p.row??'unknown'}, ${p.col??'unknown'}; WGS84 ${p.bounds?.join(', ')??'unknown'}; native ${p.nativeBounds?.join(', ')??'unknown'}.`));output.append(details);
  }
  if(mode.selectedIndex===2){output.append(el('p','Explicit regional selection: MRDEM uses 30 m ground support. The retained high-resolution centre evidence is separate; unretained high-resolution coverage is unknown. No automatic substitution or blending. Datum compatibility with another terrain source must be established before comparison; incompatible or unknown datums block that comparison.'));
   if(fine){
    output.append(el('p',`Retained fine terrain: ${fine.source}, ${fine.resolutionMetres} m. WGS84 crop envelope: ${fine.coverage.join(', ')}. Blue outline: retained fine crop envelope; gold outlines: regional center, 500 m and 1 km cells. Receipt ${fine.receipt}; digest ${fine.digest}.`));
    for(const sample of r.ray.filter(p=>p.distanceM===500||p.distanceM===1000)){
     const b=sample.bounds,f=fine.coverage,outside=b&&(b[2]<f[0]||b[0]>f[2]||b[3]<f[1]||b[1]>f[3]);
     output.append(el('p',`${sample.distanceM} m regional sample: ${sample.elevationM??'unavailable'} m ${r.datum}; ${outside?'outside retained fine terrain coverage':'outside retained fine terrain coverage not established'}. Provider high-resolution coverage beyond the retained crop is unknown.`));
    }
   }else output.append(el('p','Fine terrain footprint unavailable: cross-resolution coverage transition cannot be established.'));
  }
  output.append(el('p','Regional ground cells cannot resolve individual trees or replace a surface model. Void cells withhold their values and affected comparisons. No cross-source height comparison is calculated.'),el('p',r.limitations),el('p',`Edition: ${r.edition??'unknown'}. Static terrain: forecast valid time does not date this surface. Acquisition age and elevation uncertainty unknown unless stated by the provider.`),el('p',`Receipt (UTC): ${r.receipt}. Cache expiry (UTC): ${new Date(r.expires*1000).toISOString()}.`),el('p',r.attribution),el('p',`Retained digest: ${r.digest}. Local cache only; provider requests: ${r.sourceRequests}.`));
  zoom.disabled=false;draw();
 }
 async function load(){
  controller?.abort();const active=controller=new AbortController();record=undefined;fine=undefined;clear();zoom.disabled=true;output.replaceChildren();
  const direction=Number(bearing.value);if(!bearing.value.trim()||!Number.isFinite(direction)||direction<0||direction>360){root.querySelector('[data-status]')!.textContent='Unavailable: bearing must be between 0 and 360 degrees.';return;}
  root.querySelector('[data-status]')!.textContent='Reading retained regional terrain…';const requestedSite=site.value;
  try{const response=await fetch(`/api/extensions/v1/m4_terrain/mrdem?site=${encodeURIComponent(requestedSite)}&bearing=${direction}`,{signal:active.signal});if(!response.ok)throw Error('unavailable');const value=qualified(await response.json(),requestedSite,direction);
   let fineValue:Evidence|undefined;try{const fineResponse=await fetch(`/api/extensions/v1/m4_terrain/hrdem?site=${encodeURIComponent(requestedSite)}&bearing=${direction}`,{signal:active.signal});if(fineResponse.ok)fineValue=qualified(await fineResponse.json(),requestedSite,direction,1);}catch{/* Regional data remains usable; no unsupported fine comparison. */}
   if(active!==controller||disposed)return;record=value;fine=fineValue;render();}
  catch{if(active!==controller||active.signal.aborted||disposed)return;root.querySelector('[data-status]')!.textContent=`Unavailable at ${site.selectedOptions[0].text}. Retained MRDEM record missing, expired or malformed.`;output.append(el('p','No elevation, footprint or profile is substituted. Restore qualified local coverage before comparison.'));}
 }
 site.onchange=()=>{lastSite=site.value;context.select({site:site.value});void load();};bearing.oninput=()=>void load();mode.onchange=render;
 const off=context.subscribe(s=>{if((s.site==='st-johns'||s.site==='whitbourne')&&s.site!==lastSite){site.value=s.site;lastSite=s.site;void load();}});
 zoom.onclick=()=>{if(record){const [w,s,e,n]=record.coverage;context.basemap.getMap()?.fitBounds([[w,s],[e,n]],{padding:30,duration:0});}};
 root.querySelector<HTMLButtonElement>('[data-terrain]')!.onclick=()=>context.openPanel('m4-terrain');root.querySelector<HTMLButtonElement>('[data-back]')!.onclick=()=>context.openPanel('m4-api');
 context.app.addEventListener('mapstate',draw);host.append(root);if(!controller){const selected=context.getSelection().site;if(selected==='whitbourne')site.value=selected;lastSite=site.value;void load();}
 return()=>{disposed=true;off();controller?.abort();clear();map?.off('style.load',draw);context.app.removeEventListener('mapstate',draw);root.remove();};
}});}} satisfies Extension;
