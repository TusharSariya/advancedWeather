import type { Map } from 'maplibre-gl';
import { textElement as el } from '../kit/primitives';
type Cell={code:number|null;label:string;mask:number;bounds:number[];distanceM?:number};
type Evidence={site:string;source:string;edition:number;receipt:string;expires:number;digest:string;attribution:string;limitation:string;coverage:number[];center:Cell;ray:Cell[];counts:Record<string,number>;colors:Record<string,string>;masked:number};
export function worldcover(host:HTMLElement,getMap:()=>Map|undefined){
 const id='m4-worldcover';let controller:AbortController|undefined,record:Evidence|undefined,map:Map|undefined;
 const clear=()=>{if(map?.getLayer(id+'-footprint'))map.removeLayer(id+'-footprint');if(map?.getSource(id+'-footprint'))map.removeSource(id+'-footprint');if(map?.getLayer(id))map.removeLayer(id);if(map?.getSource(id))map.removeSource(id);};
 const draw=()=>{clear();if(!record||!map?.isStyleLoaded())return;
 map.addSource(id,{type:'geojson',data:{type:'FeatureCollection',features:record.ray.map(c=>{const [w,s,e,n]=c.bounds;return {type:'Feature',properties:{color:c.code===null?'#888888':'#'+record!.colors[c.code]},geometry:{type:'Polygon',coordinates:[[[w,s],[e,s],[e,n],[w,n],[w,s]]]}};})}});
 const [w,s,e,n]=record.coverage;map.addSource(id+'-footprint',{type:'geojson',data:{type:'Feature',properties:{},geometry:{type:'LineString',coordinates:[[w,s],[e,s],[e,n],[w,n],[w,s]]}}});
 map.addLayer({id:id+'-footprint',type:'line',source:id+'-footprint',paint:{'line-color':'#ffffff','line-width':2,'line-dasharray':[2,2]}});
 map.addLayer({id,type:'fill',source:id,paint:{'fill-color':['get','color'],'fill-opacity':0.8,'fill-outline-color':'#ffffff'}});
 };
 const update=async(site:string,bearing:number,enabled:boolean)=>{
 controller?.abort();controller=new AbortController();const active=controller;record=undefined;clear();host.replaceChildren(el('h3','ESA WorldCover native cells'));
 if(!enabled){host.append(el('p','WorldCover withheld by synthetic evidence mode.'));return;}
 host.append(el('p','Reading retained local WorldCover…'));
 try{const response=await fetch(`/api/extensions/v1/m4_terrain/worldcover?site=${site}&bearing=${bearing}`,{signal:active.signal});if(!response.ok)throw Error();const value:Evidence=await response.json();if(active!==controller)return;record=value;
 host.replaceChildren(el('h3','ESA WorldCover native cells'),el('p',`${value.source} · annual edition ${value.edition}, not a weather valid time. Centre: ${value.center.label} (${value.center.code ?? 'unknown'}), availability mask ${value.center.mask}.`));
 host.append(el('p',`Receipt ${value.receipt}; cache expiry ${new Date(value.expires*1000).toISOString()}. Retained footprint contains ${Object.keys(value.counts).length} classes and ${value.masked} masked cells.`));
 const zoom=el('button','Zoom to retained land-cover footprint');zoom.type='button';zoom.onclick=()=>{const [w,s,e,n]=value.coverage;getMap()?.fitBounds([[w,s],[e,n]],{padding:30,duration:0});};host.append(zoom);
 const rows=el('details','');rows.append(el('summary',`Inspect ${value.ray.length} native cells along ${bearing%360}° true bearing`));
 value.ray.forEach(c=>rows.append(el('p',`${c.distanceM} m: ${c.label} (${c.code??'unknown'}); mask ${c.mask}; bounds ${c.bounds.map(v=>v.toFixed(6)).join(', ')}`)));host.append(rows,el('p','White dashed box: retained 401 × 401 pixel crop; coloured squares: inspected native pixels only. Unpainted cells are not classified by this overlay.'),el('p',value.limitation),el('p',value.attribution),el('p',`SHA-256 ${value.digest}. Local cache only; zero provider requests.`));
 const next=getMap();if(next!==map){map?.off('style.load',draw);map=next;map?.on('style.load',draw);}draw();
 }catch{if(active===controller&&!active.signal.aborted){record=undefined;clear();host.replaceChildren(el('h3','ESA WorldCover native cells'),el('p','WorldCover unavailable: retained record missing, expired or malformed. No substitute classes.'));}}
 };
 return {update,destroy(){controller?.abort();clear();map?.off('style.load',draw);}};
}
