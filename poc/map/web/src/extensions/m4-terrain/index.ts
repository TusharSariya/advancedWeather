import { nativeTerrain } from './native';
import { worldcover } from './worldcover';
import { sector } from './sector';
import { Marker } from 'maplibre-gl';
import type { Extension } from '../api';
import { panel, textElement as el } from '../kit/primitives';
import evidence from './evidence.json';
import './style.css';
export default {id:'m4-terrain',version:1,activate(context) {
 return context.panel({id:'m4-terrain',title:'Terrain coverage',group:'Site',mount(host) {
 const root=panel('Terrain coverage','Retained provider terrain and building evidence · exact public anchors only');
 root.classList.add('m4-terrain');
 const site=document.createElement('select'); site.setAttribute('aria-label','Terrain town');
 ['St. John’s','Whitbourne'].forEach((s,i)=>site.add(new Option(s,String(i))));
 const heading=document.createElement('input'); heading.type='range'; heading.min='0'; heading.max='360'; heading.step='1'; heading.value='0'; heading.setAttribute('aria-label','True north clockwise direction');
 const height=document.createElement('input'); height.type='number'; height.min='0'; height.max='20'; height.value='1.7'; height.step='0.1'; height.setAttribute('aria-label','Observer height above ground');
 const fault=document.createElement('select'); fault.setAttribute('aria-label','Terrain evidence mode');
 ['retained','missing (synthetic check)','stale (synthetic check)'].forEach(s=>fault.add(new Option(s,s)));
 for(const [label,input] of [['Town',site],['Direction',heading],['Height above ground (m)',height],['Evidence mode',fault]] as const){const l=el('label',label); l.append(input);root.append(l);}
 const output=el('div','');output.setAttribute('aria-live','polite');root.append(output);host.append(root);
 const coverHost=el('div','');root.append(coverHost);const cover=worldcover(coverHost,()=>context.basemap.getMap());
 const nativeHost=el('div','');root.append(nativeHost);const native=nativeTerrain(nativeHost,()=>context.basemap.getMap());
 let marker:Marker|undefined;
 const layer='m4-terrain-sector';
 let observed:ReturnType<typeof context.basemap.getMap>;
 const clearSector=()=>{if(observed?.getLayer(layer))observed.removeLayer(layer);if(observed?.getSource(layer))observed.removeSource(layer);delete root.dataset.sector;};

 function draw(){
 marker?.remove();marker=undefined;clearSector();
 if(fault.value!=='retained')return;
 const r=evidence[Number(site.value)],map=context.basemap.getMap();if(!map)return;
 if(observed!==map){observed?.off('style.load',draw);observed=map;map.on('style.load',draw);}
 if(map.isStyleLoaded()){
 const geometry=sector(r.latitude,r.longitude,Number(heading.value));
 map.addSource(layer,{type:'geojson',data:{type:'Feature',properties:{},geometry:{type:'MultiLineString',coordinates:geometry.rays}}});
 map.addLayer({id:layer,type:'line',source:layer,paint:{'line-color':'#edcf83','line-width':2,'line-dasharray':[3,2]}});
 root.dataset.sector=geometry.left+','+geometry.right;
 }
 const b=document.createElement('button');b.className='terrain-bearing';
 b.setAttribute('aria-label','Inspect terrain anchor and bearing');
 const arrow=document.createElement('span');arrow.textContent='↑';b.append(arrow);
 b.title=(r.terrain_cell?'Original bundled NRCan centre sample':'Original bundled snapshot: no paired NRCan coverage')+' · bearing '+heading.value+'°';
 b.onclick=e=>{e.stopPropagation();heading.focus();};
 marker=new Marker({element:b,rotation:Number(heading.value),rotationAlignment:'map'})
 .setLngLat([r.longitude,r.latitude]).addTo(map);
 }
 context.app.addEventListener('mapstate',draw);
 function render(){
 native.update(site.value==='0'?'st-johns':'whitbourne',Number(heading.value),fault.value==='retained');
 void cover.update(site.value==='0'?'st-johns':'whitbourne',Number(heading.value),fault.value==='retained');
 draw();
 output.replaceChildren();const r=evidence[Number(site.value)];const az=Number(heading.value)%360;
 output.append(el('p',`${r.latitude}, ${r.longitude} · WGS84 · direction ${heading.value}° (${az}° normalized)`));
 output.append(el('p','Actual clearance unknown. Trees and fine horizon coverage unresolved; building footprints alone do not establish clearance. No panorama required.'));
 if(fault.value!=='retained'){output.append(el('p',`${fault.value}: withheld terrain values. Restore retained evidence using Evidence mode.`));return;}
 const left=Math.floor(az/7.5),right=(left+1)%48, a=r.bearings[left],b=r.bearings[right];
 const interpolated=a[1]+(az-a[0])/7.5*(b[1]-a[1]);
 output.append(el('p','Dashed map rays show the selected bearing and its two native 7.5° PVGIS brackets. Their 10 km display length is arbitrary and does not describe coverage or clearance.'));
 output.append(el('h3','Horizon direction'),el('p',`PVGIS coarse interpolation ${interpolated.toFixed(2)}°; samples ${a[0]}°: ${a[1]}° and ${b[0]}°: ${b[1]}°. These are not uncertainty bounds.`));
 const svg=document.createElementNS('http://www.w3.org/2000/svg','svg');svg.setAttribute('viewBox','0 0 360 100');svg.setAttribute('role','img');svg.setAttribute('aria-label','Coarse terrain horizon, north at both ends, elevation scale 0 to 20 degrees');
 const line=document.createElementNS(svg.namespaceURI,'polyline');line.setAttribute('points',[...r.bearings,[360,r.bearings[0][1]]].map(([x,y])=>`${x},${100-y*5}`).join(' '));line.setAttribute('fill','none');line.setAttribute('stroke','currentColor');svg.append(line);const bearing=document.createElementNS(svg.namespaceURI,'line');bearing.setAttribute('x1',String(az));bearing.setAttribute('x2',String(az));bearing.setAttribute('y1','0');bearing.setAttribute('y2','100');bearing.setAttribute('stroke','#edcf83');bearing.setAttribute('stroke-dasharray','3 2');bearing.setAttribute('data-bearing',String(az));svg.append(bearing);output.append(svg,el('p','N 0° · E 90° · S 180° · W 270° · N 360°. Elevation scale 0–20°.'));
 const c=r.terrain_cell;
 output.append(el('h3','Original bundled NRCan heights and footprint'));
 if(c){output.append(el('p',`NRCan ground ${c.ground_m} m; surface ${c.surface_m} m; CGVD2013. Resolution ${c.resolution_m.join(' × ')} m. Centre pixel only.`));
 const h=Number(height.value);output.append(el('p',height.value!==''&&Number.isFinite(h)&&h>=0&&h<=20?`Hypothetical observer ground + height: ${(c.ground_m+h).toFixed(2)} m CGVD2013. No PVGIS height adjustment: datum compatibility unverified.`:'Invalid observer height: hypothetical elevation withheld.'));
 const pre=el('pre',`${c.horizontal_reference} centre-cell footprint\n${JSON.stringify(c.footprint_projected)}\nSubpixel offset not retained.`);output.append(pre);
 }else output.append(el('p','No retained valid paired NRCan cell in the original bundled snapshot at this anchor. Current HRDEM coverage appears below.'));
 output.append(el('p','The original bundled NRCan snapshot contains only a centre cell. Current fine and medium sections appear below. MRDEM terrain and Overture building availability are shown below. Coverage does not establish obstruction clearance.'));
 output.append(el('h3','Provenance and uncertainty'),el('p',`PVGIS v5_3 / European Union JRC; nominal 90 m; receipt ${r.profile?.received_utc}. Vertical datum, terrain edition, release, validity and angular error unknown. Static terrain is not the December 22 forecast.`));
 const details=el('details','');details.append(el('summary','Retained source and footprint record'),el('pre',JSON.stringify({...r,bearings:undefined},null,2)));output.append(details,el('p','NRCan attribution: OGL-Canada-2.0. Offline bundled evidence: zero provider requests.'));
 }
 const selection=context.getSelection().site;if(selection==='whitbourne')site.value='1';
 site.onchange=()=>{context.select({site:site.value==='0'?'st-johns':'whitbourne'});render();};
 [site,heading,height,fault].forEach(c=>c.addEventListener('input',render));render();
 return ()=>{native.destroy();cover.destroy();clearSector();observed?.off('style.load',draw);marker?.remove();context.app.removeEventListener('mapstate',draw);root.remove();};
 }});
}} satisfies Extension;
