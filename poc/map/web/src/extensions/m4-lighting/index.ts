import type {Extension} from '../api';
export default {id:'m4-lighting',version:1,activate(context){return context.panel({id:'m4-lighting',title:'Directional lighting',group:'Lighting',mount(host){
 host.innerHTML='<h2>Directional satellite radiance</h2><label>Lighting site<select data-site><option value="st-johns">St. John’s</option><option value="whitbourne">Whitbourne</option></select></label><label>Lighting product<select data-product><option>daily</option><option>monthly</option><option>annual</option></select></label><label>Source date<select data-day></select></label><label>Lighting bearing<input data-bearing type="range" min="0" max="359" value="0"></label><button data-zoom>Zoom to lighting sample</button><p role="status"></p><div data-result></div>';
 host.style.overflowWrap='anywhere';host.querySelectorAll<HTMLElement>('input,select').forEach(e=>e.style.cssText='display:block;max-width:100%;min-height:44px');
 const select=(s:string)=>host.querySelector<HTMLInputElement>(s)!;
 const result=host.querySelector<HTMLElement>('[data-result]')!,status=host.querySelector<HTMLElement>('[role=status]')!;
 const dates:Record<string,string[]>={daily:['2025-01-01','2026-01-01','2025-08-01','2026-08-01'],monthly:['2025-04-01','2026-04-01','2025-08-01','2026-08-01'],annual:['2023-01-01','2024-01-01']};
 const resetDates=()=>{const day=host.querySelector<HTMLSelectElement>('[data-day]')!;day.replaceChildren(...dates[select('[data-product]').value].map(d=>new Option(d,d)));day.value=dates[select('[data-product]').value][1];};
 resetDates();select('[data-site]').value=context.getSelection().site??'st-johns';
 let controller:AbortController|undefined,dead=false,map=context.basemap.getMap();const id='m4-lighting-pixels';
 const clear=()=>{if(map?.getLayer(id))map.removeLayer(id);if(map?.getSource(id))map.removeSource(id);};
 let frame:any;let dirty=true;const draw=()=>{if(!dirty)return;clear();if(!frame||!map?.isStyleLoaded())return;dirty=false;map.addSource(id,{type:'geojson',data:{type:'FeatureCollection',features:frame.cells.filter((c:any)=>c.eligible&&c.inSector).map((c:any)=>({type:'Feature',properties:{radiance:c.radiance},geometry:{type:'Point',coordinates:[c.lon,c.lat]}}))}});map.addLayer({id,type:'circle',source:id,paint:{'circle-radius':4,'circle-color':['interpolate',['linear'],['get','radiance'],0,'#102944',1,'#5487a0',10,'#f0cb59',100,'#f06435'],'circle-opacity':.65}});};
 map?.on('idle',draw);
 const text=(v:string)=>{const p=document.createElement('p');p.textContent=v;result.append(p);};
 async function read(){controller?.abort();const own=controller=new AbortController();frame=undefined;clear();result.replaceChildren();status.textContent='Reading retained lighting…';try{
 const q=new URLSearchParams({site:select('[data-site]').value,product:select('[data-product]').value,day:select('[data-day]').value,bearing:select('[data-bearing]').value});
 const r=await fetch('/api/extensions/v1/m4_lighting/sector?'+q,{signal:own.signal});if(!r.ok)throw Error();const d=await r.json();if(dead||own.signal.aborted)return;frame=d;dirty=true;status.textContent=d.source+' · '+d.day;draw();
 text('Bearing '+d.bearing+'° ±30° · '+d.eligible+'/'+d.total+' eligible cells · mean '+(d.mean??'unknown')+' '+d.units);
 for(const b of d.bands)text(b.label+' km · '+b.eligible+'/'+b.total+' · '+(b.mean??'unknown')+' '+d.units);
 text('Colour ramp · 0 blue · 1 steel blue · 10 yellow · 100 orange '+d.units+'. Only eligible sector cells are painted.');text(d.limitations);text('Dated MODIS snow is available through Snow context. No qualified co-located snow and radiance pair is retained.');text('Terrain screening unknown. Source elevations and scattered light are not supplied. Local lamp glare and ground sky brightness remain unknown.');
 text('Received '+d.receipt+' · expires '+new Date(d.expires*1000).toISOString()+' · '+d.attribution+' · '+d.digest);
 const label=document.createElement('label');label.textContent='Inspect lighting pixel';const pick=document.createElement('select');pick.style.maxWidth='100%';for(const c of d.cells)pick.add(new Option(c.row+', '+c.col,String(c.row*49+c.col)));label.append(pick);result.append(label);const info=document.createElement('p');result.append(info);pick.onchange=()=>{const c=d.cells[+pick.value];info.textContent='Radiance '+(c.radiance??'unknown')+' · '+c.reason+' · QC '+(c.quality??'unknown')+' · cloud mask '+(c.cloudMask??'unknown')+' · coverage '+(c.coverage??'unknown')+' · snow '+(c.snow??'unknown')+' · retrieval age '+(c.ageDays??'unknown')+' days · gap-filled '+(c.gapFilled??'unknown');};pick.onchange(new Event('change'));
 }catch{if(!own.signal.aborted&&!dead){status.textContent='Lighting unavailable';frame=undefined;clear();}}}
 host.querySelectorAll('input,select').forEach(e=>e.addEventListener('change',()=>{if(e===select('[data-product]'))resetDates();if(e===select('[data-site]'))context.select({site:select('[data-site]').value});void read();}));
 host.querySelector<HTMLButtonElement>('[data-zoom]')!.onclick=()=>{if(frame){const xs=frame.cells.map((c:any)=>c.lon),ys=frame.cells.map((c:any)=>c.lat);map?.fitBounds([[Math.min(...xs),Math.min(...ys)],[Math.max(...xs),Math.max(...ys)]],{padding:{left:30,right:innerWidth>900?450:30,top:30,bottom:30},duration:0});}};void read();
 return()=>{dead=true;controller?.abort();map?.off('idle',draw);clear();};
 }});}} satisfies Extension;
