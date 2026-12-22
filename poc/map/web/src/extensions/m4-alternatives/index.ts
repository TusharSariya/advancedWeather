import {historyView} from './history';
import type { Extension } from '../api';
import { providerClock, local } from '../m3-clock/model';
import { Marker } from 'maplibre-gl';
type Point={site:string;value:number;hrdpsReference:number;differencePoints:number;gridPoint:number[];gridIndex:number;distanceKm:number};
type Evidence={status:string;valid:string;initialization:string;receipt:string;hrdpsReceipt:string;attribution:string;points:Point[];regional:{lat:number;lon:number;value:number|null}[]};
const el=(tag:string,text='')=>{const e=document.createElement(tag);e.textContent=text;return e;};
export default {id:'m4-alternatives',version:1,activate(context){
 return context.panel({id:'m4-alternatives',title:'Other forecast evidence',mount(host){
  const root=el('section');root.style.cssText='overflow-wrap:anywhere;max-width:100%';
  root.append(el('h2','IFS and HRDPS'),el('p','Total cloud · deterministic forecasts · native nearest cells'));
  const model=document.createElement('select');model.setAttribute('aria-label','Comparison model');
  for(const [v,t] of [['pair','IFS and HRDPS'],['ifs','IFS control'],['hrdps','HRDPS']])model.add(new Option(t,v));
  const time=document.createElement('select');time.setAttribute('aria-label','Comparison valid time');
  const button=el('button','Read retained local IFS capture');
  const status=el('p');status.setAttribute('role','status');
  const cards=el('div'),details=el('details');details.append(el('summary','Source and grid details'));
  const provenance=el('p');details.append(provenance);
  for(const c of [model,time,button])c.style.cssText='width:100%;min-height:44px;margin:6px 0';
  root.append(model,time,button,status,cards,details,el('p','Regional IFS cells and two-town comparisons share one retained hour. Provider release time remains unknown.'));
  host.append(root);
  const closeHistory=historyView(context,root);
  let evidence:Evidence|null=null,generation=0,closed=false,abort=new AbortController(),markers:Marker[]=[];
  const layer='m4-ifs-regional';
  const clear=()=>{delete root.dataset.renderedCells;const map=context.basemap.getMap();if(map?.getLayer(layer))map.removeLayer(layer);if(map?.getSource(layer))map.removeSource(layer);markers.forEach(m=>m.remove());markers=[];cards.replaceChildren();};
  let observedMap:ReturnType<typeof context.basemap.getMap>;
  function bindMap(){
   const map=context.basemap.getMap();
   if(map!==observedMap){observedMap?.off('style.load',render);observedMap=map;map?.on('style.load',render);}
   render();
  }
  function render(){
   clear();const s=providerClock.state;
   time.replaceChildren(...providerClock.times.map(t=>new Option(local(t),t)));time.value=s?.validUtc??'';
   const valid=s?.validUtc;const trusted=s?.area?.provenance.source==='HRDPS'&&s.area.provenance.synthetic===false&&s.run===s.area.provenance.run;const paired=trusted&&evidence&&valid&&Date.parse(evidence.valid)===Date.parse(valid)&&Date.parse(s.run)===Date.parse(evidence.initialization);
   status.textContent=s?.loading?'Loading selected hour…':paired?'retained-capture · '+local(valid!):'IFS unavailable at this hour. HRDPS remains independently available.';
   if(!s||s.loading||s.error)return;
   if(!trusted){status.textContent='Qualified HRDPS comparison unavailable. Model or run does not match.';return;}
   const map=context.basemap.getMap();
   if(paired&&evidence&&evidence.regional.length&&model.value!=='hrdps'&&map?.isStyleLoaded()){
    map.addSource(layer,{type:'geojson',data:{type:'FeatureCollection',features:evidence.regional.filter(c=>c.value!==null).map(c=>({type:'Feature',properties:{cloud:c.value},geometry:{type:'Polygon',coordinates:[[[c.lon-.125,c.lat-.125],[c.lon+.125,c.lat-.125],[c.lon+.125,c.lat+.125],[c.lon-.125,c.lat+.125],[c.lon-.125,c.lat-.125]]]}}))}});
    map.addLayer({id:layer,type:'fill',source:layer,paint:{'fill-color':['interpolate',['linear'],['get','cloud'],0,'#142f50',50,'#6f9cbd',100,'#f3f6ff'],'fill-opacity':0.65}});
    if(map.getLayer(layer)&&map.getSource(layer))root.dataset.renderedCells=String(evidence.regional.filter(c=>c.value!==null).length);
    cards.append(el('p','IFS total cloud · 0% dark blue · 50% blue · 100% white. 221 native 0.25° cells, 46–49°N and 55–51°W. Masked cells are transparent.'));
   }
   for(const [site,key,name] of [['st-johns','stjohns','St. John’s'],['whitbourne','whitbourne','Whitbourne']]){
    const h=s.area?.cells.find(c=>c.index===s.area?.sites[key]);
    const p=paired?evidence!.points.find(p=>p.site===site):undefined;
    const article=el('article');article.style.cssText='border:1px solid #7895a2;border-radius:10px;padding:12px;margin:12px 0;background:#19353e';
    article.append(el('h3',name));
    if(model.value!=='hrdps')article.append(el('p',p?'IFS '+p.value.toFixed(1)+'% cloud':'IFS unavailable'));
    if(model.value!=='ifs')article.append(el('p','HRDPS '+(h?.value==null?'unavailable':h.value.toFixed(3)+'%')));
    if(model.value==='pair'&&p&&h?.value!=null)article.append(el('strong','IFS − HRDPS '+(p.value-h.value>=0?'+':'')+(p.value-h.value).toFixed(3)+' percentage points'));
    if(p)article.append(el('p','IFS cell '+p.gridIndex+' · '+p.distanceKm.toFixed(2)+' km from town · '+p.gridPoint.join(', ')));
    if(h)article.append(el('p','HRDPS cell '+h.index+' · '+h.lat.toFixed(5)+', '+h.lon.toFixed(5)));
    cards.append(article);
    const map=context.basemap.getMap();
    for(const [kind,lon,lat] of [...(p&&model.value!=='hrdps'?[['IFS',p.gridPoint[1],p.gridPoint[0]]]:[]),...(h&&model.value!=='ifs'?[['HRDPS',h.lon,h.lat]]:[])]){
     if(!map)continue;
     const point=document.createElement('button');point.textContent=String(kind);point.setAttribute('aria-label',name+' '+kind+' native point');
     point.style.cssText='border:2px solid #9dffe1;background:#10252b;color:white;border-radius:20px;min-height:44px;padding:8px;z-index:3';
     point.onclick=e=>{e.stopPropagation();context.select({site});article.tabIndex=-1;article.focus();article.scrollIntoView({block:'nearest'});};
     markers.push(new Marker({element:point,anchor:(site==='st-johns')===(kind==='IFS')?'top':'bottom'}).setLngLat([Number(lon),Number(lat)]).addTo(map));
    }
   }
  }
  async function read(){
   const token=++generation;abort.abort();abort=new AbortController();evidence=null;clear();status.textContent='Reading local cache…';provenance.textContent='';
   try{
    const r=await fetch('/api/extensions/v1/m4_alternatives/replay',{signal:abort.signal});if(!r.ok)throw Error();
    const d:Evidence=await r.json();
    if(closed||token!==generation)return;
    if(d.status!=='retained-capture'||d.points?.length!==2||new Set(d.points.map(p=>p.site)).size!==2||d.points.some(p=>!['st-johns','whitbourne'].includes(p.site)||!Number.isFinite(p.value)||p.value<0||p.value>100||!Number.isFinite(p.distanceKm)||!Number.isInteger(p.gridIndex)||p.gridPoint?.length!==2||!p.gridPoint.every(Number.isFinite))||![d.valid,d.initialization,d.receipt].every(t=>Number.isFinite(Date.parse(t))))throw Error();
    if(!Array.isArray(d.regional)||![0,221].includes(d.regional.length)||d.regional.some(c=>!Number.isFinite(c.lat)||!Number.isFinite(c.lon)||c.lat<46||c.lat>49||c.lon< -55||c.lon> -51||(c.value!==null&&(!Number.isFinite(c.value)||c.value<0||c.value>100))))throw Error();
    evidence=d;provenance.textContent=d.attribution+'. Initialization '+d.initialization+'. IFS receipt '+d.receipt+'. HRDPS reference receipt '+d.hrdpsReceipt+'. Provider release unknown. IFS entire-atmosphere control and HRDPS total cloud use different native grids.';
    render();
   }catch{if(!closed&&token===generation){render();status.textContent='Local IFS evidence unavailable. No replacement was fetched.';}}
  }
  button.onclick=()=>void read();model.onchange=render;
  time.onchange=()=>{providerClock.pause();void providerClock.select(providerClock.times.indexOf(time.value));};
  const off=providerClock.subscribe(render);context.app.addEventListener('mapstate',bindMap);
  bindMap();
  void providerClock.init().then(()=>{if(!closed)void read();});
  return()=>{closeHistory();closed=true;generation++;abort.abort();off();clear();context.app.removeEventListener('mapstate',bindMap);observedMap?.off('style.load',render);root.remove();};
 }});
}} satisfies Extension;
