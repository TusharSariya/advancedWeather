import type {ExtensionContext} from '../api';
import {providerClock} from '../m3-clock/model';
function camsPanel(host:HTMLElement,context:ExtensionContext){
 const root=document.createElement('section');root.innerHTML='<h3>CAMS aerosol optical depth</h3><p>Dimensionless column optical depth. Wavelength and species follow the selected band. Forecast error bounds and local telescope performance unknown.</p><label>Aerosol band<select aria-label="CAMS aerosol band"></select></label><button>Read retained CAMS</button><p aria-live="polite"></p><div></div>';host.append(root);
 const select=root.querySelector('select')!,status=root.querySelector('p[aria-live]')!,details=root.querySelector('div')!;
 for(const e of root.querySelectorAll<HTMLElement>('select,button'))e.style.cssText='width:100%;min-height:44px';
 let frames:any[]=[],generation=0,failed=false;
 const dated=(utc:string)=>utc+' · '+new Date(utc).toLocaleString('en-CA',{timeZone:'America/St_Johns'})+' America/St_Johns';
 const layer='m4-source-10-cams';
 const site=document.createElement('select');site.setAttribute('aria-label','Aerosol site');for(const [v,t] of [['st-johns','St. John’s'],['whitbourne','Whitbourne']])site.add(new Option(t,v));site.value=context.getSelection().site==='whitbourne'?'whitbourne':'st-johns';root.prepend(site);site.onchange=()=>context.select({site:site.value});
 const cellsSelect=document.createElement('select');cellsSelect.setAttribute('aria-label','CAMS native cell');root.append(cellsSelect);const cellDetail=document.createElement('p');root.append(cellDetail);
 const clear=()=>{const map=context.basemap.getMap();
 if(map?.getLayer(layer))map.removeLayer(layer);
 if(map?.getSource(layer))map.removeSource(layer);details.replaceChildren();cellsSelect.replaceChildren();cellDetail.textContent='';delete root.dataset.camsCells;};
 const render=()=>{clear();if(failed){select.disabled=true;status.textContent='CAMS unavailable or invalid. No provider request.';return;}
 const frame=frames.find(f=>f.valid===providerClock.state?.validUtc);
 if(!frame){select.disabled=true;status.textContent='CAMS unavailable at this forecast hour. Retained hours are 00 and 03 UTC.';return;}
 select.disabled=false;
 const band=frame.layers.find((b:any)=>b.band===select.value);
 if(!band)return;
 status.textContent=frame.asset+' · valid '+dated(frame.valid)+' · initialization '+dated(frame.initialization)+' · receipt '+dated(frame.receipt)+' · retention ends '+dated(new Date(frame.expires*1000).toISOString());
 const p=document.createElement('p');p.textContent=band.band+' · units 1 · Blue 0, yellow 0.5, red 1. Copernicus / ECMWF via Earth Engine. Masks remain gaps.';details.append(p);
 for(const [name,lat,lon] of [['St. John’s',47.56,-52.71],['Whitbourne',47.42,-53.55]] as const){
 const cell=[...band.cells].sort((a,b)=>(a.latitude-lat)**2+(a.longitude-lon)**2-((b.latitude-lat)**2+(b.longitude-lon)**2))[0];
 const line=document.createElement('p');line.textContent=name+' · '+(cell.value??'Masked')+' at '+cell.latitude.toFixed(3)+', '+cell.longitude.toFixed(3);details.append(line);}
 band.cells.forEach((c:any,i:number)=>cellsSelect.add(new Option(c.latitude.toFixed(2)+', '+c.longitude.toFixed(2),String(i))));
 const inspect=()=>{const c=band.cells[Number(cellsSelect.value)];cellDetail.textContent=c?band.species+' · '+band.wavelengthNm+' nm · '+band.level+' · '+(c.value===null?'Unknown masked cell':String(c.value)+' dimensionless'):'';};
 cellsSelect.onchange=inspect;inspect();
 const map=context.basemap.getMap();
 if(!map?.isStyleLoaded())return;
 const cells=band.cells.filter((c:any)=>c.value!==null);
 map.addSource(layer,{type:'geojson',data:{type:'FeatureCollection',features:cells.map((c:any)=>({type:'Feature',properties:{aod:c.value},geometry:{type:'Polygon',coordinates:[[[c.longitude-.2,c.latitude-.2],[c.longitude+.2,c.latitude-.2],[c.longitude+.2,c.latitude+.2],[c.longitude-.2,c.latitude+.2],[c.longitude-.2,c.latitude-.2]]]}}))}});
 map.addLayer({id:layer,type:'fill',source:layer,paint:{'fill-color':['interpolate',['linear'],['get','aod'],0,'#3285bd',.5,'#f5df74',1,'#d54d4d'],'fill-opacity':.6}});
 root.dataset.camsCells=String(cells.length);
 };
 root.querySelector('button')!.onclick=async()=>{const token=++generation;failed=false;frames=[];select.replaceChildren();select.disabled=true;clear();try{const response=await fetch('/api/extensions/v1/m4_optics/cams');
 const d=await response.json();
 if(token!==generation)return;
 if(!response.ok||!Array.isArray(d.frames))throw Error();
 for(const f of d.frames)for(const b of f.layers){if(!f.usageRights?.terms || b.level!=='atmospheric column' || !Number.isFinite(b.wavelengthNm) || b.units!=='1'||b.cells.length!==48||b.cells.some((c:any)=>!Number.isFinite(c.latitude)||Math.abs(c.latitude)>90||!Number.isFinite(c.longitude)||Math.abs(c.longitude)>180||![0,1].includes(c.mask)||c.mask===0&&c.value!==null||c.value!==null&&(!Number.isFinite(c.value)||c.value<0)))throw Error();}
 frames=d.frames;select.replaceChildren();for(const b of frames[0]?.layers??[])select.add(new Option(b.band,b.band));
 render();
 }catch{if(token===generation){failed=true;frames=[];select.replaceChildren();select.disabled=true;clear();status.textContent='CAMS unavailable or invalid. No provider request.';}}};
 select.onchange=render;
 const off=providerClock.subscribe(render);context.app.addEventListener('mapstate',render);
 return()=>{generation++;off();clear();context.app.removeEventListener('mapstate',render);root.remove();};
}

import type {Extension} from '../api';
export default {id:'m4-source-10',version:1,activate(context){
 return context.panel({id:'m4-source-10',title:'CAMS column aerosols',mount(host){
 host.classList.add('m4-source-10');host.style.overflowWrap='anywhere';
 const back=document.createElement('button');back.textContent='Back to source catalogue';back.onclick=()=>context.openPanel('m4-api');host.append(back);
 const cleanup=camsPanel(host,context);
 const optics=document.createElement('button');optics.textContent='Open optical conditions';optics.onclick=()=>context.openPanel('m4-optics');host.append(optics);
 for(const e of host.querySelectorAll<HTMLElement>('select,button'))e.style.cssText='width:100%;min-height:44px';
 return()=>{cleanup();host.replaceChildren();host.classList.remove('m4-source-10');};
 }});
}} satisfies Extension;
