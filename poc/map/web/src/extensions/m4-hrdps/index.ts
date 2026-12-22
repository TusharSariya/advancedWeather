import { Marker } from 'maplibre-gl';
import type { Extension } from '../api';
import { providerClock } from '../m3-clock/model';
import { panel, textElement as el } from '../kit/primitives';

type Area={key:{source:string;field:string;valid:string};fullReceiptUtc:string;units:string;cells:{index:number;lat:number;lon:number;value:number|null}[];sites:Record<string,number>};
export default {id:'m4-hrdps',version:1,activate(context) {
 return context.panel({id:'m4-hrdps',title:'HRDPS weather layers',group:'Weather',mount(host) {
  const root=panel('HRDPS weather layers','Real local cache · Data Source: Environment and Climate Change Canada');
  const field=document.createElement('select'); field.setAttribute('aria-label','HRDPS weather field');
  for(const [value,title] of [['TCDC','Total cloud · %'],['TMP','Temperature · K'],['DPT','Dew point · K'],['RH','Relative humidity · %'],['WIND','Wind speed · m/s']]) field.add(new Option(title,value));
  const time=document.createElement('select');time.setAttribute('aria-label','HRDPS valid hour');
  for(const hour of ['00','01','02','03'])time.add(new Option(`December 23 ${hour}:00 UTC`,`2026-12-23T${hour}:00:00Z`));
  const output=el('div','');output.setAttribute('aria-live','polite');root.append(field,time,output);host.append(root);
  let disposed=false;
  let generation=0, controller:AbortController|undefined;
  let markers:Marker[]=[];
  let regional:Area['cells']=[];
  const layerId='m4-hrdps-regional';
  const clear=()=>{const map=context.basemap.getMap();if(map?.getLayer(layerId))map.removeLayer(layerId);if(map?.getSource(layerId))map.removeSource(layerId);markers.forEach(m=>m.remove());markers=[];};
  root.style.overflowWrap='anywhere';
  for(const control of [field,time]){control.style.width='100%';control.style.minHeight='44px';}
  let points:Area|undefined;
  function draw(){
   clear();const map=context.basemap.getMap();if(disposed||!map||!points)return;
   if(regional.length && map.isStyleLoaded()){
    const values=regional.flatMap(c=>c.value===null?[]:[c.value]);
    const low=Math.min(...values),high=Math.max(...values);
    map.addSource(layerId,{type:'geojson',data:{type:'FeatureCollection',features:regional.filter(c=>c.value!==null).map(c=>({type:'Feature',properties:{value:c.value},geometry:{type:'Point',coordinates:[c.lon,c.lat]}}))}});
    map.addLayer({id:layerId,type:'circle',source:layerId,paint:{'circle-radius':4,'circle-opacity':0.75,'circle-color':high>low?['interpolate',['linear'],['get','value'],low,'#3569ae',high,'#f8b64b']:'#3569ae'}});
   }
   for(const name of ['stjohns','whitbourne']){
    const p=points.cells.find(c=>c.index===points!.sites[name]);if(!p)continue;
    const button=document.createElement('button');button.type='button';button.dataset.hrdpsMarker=name;
    button.textContent=(name==='stjohns'?'St. John’s':'Whitbourne')+' · '+(p.value===null?'Unknown':p.value.toFixed(3)+' '+points.units);
    button.style.cssText='z-index:3;color:#edf6f6;background:#143c47;border:2px solid #93e5d3;border-radius:8px;padding:8px;min-height:44px;max-width:170px;font:12px system-ui';
    button.onclick=e=>{e.stopPropagation();context.select({site:name==='stjohns'?'st-johns':name});};
    markers.push(new Marker({element:button,anchor:'bottom'}).setLngLat([p.lon,p.lat]).addTo(map));
   }
  }
  context.app.addEventListener('mapstate',draw);
  async function render() {
   if(disposed)return;
   const current=++generation;controller?.abort();controller=new AbortController();output.replaceChildren();points=undefined;regional=[];clear();
   const clock=providerClock.state;const valid=clock?.validUtc;
   if(clock?.loading){output.append(el('p','Reading local forecast…'));return;}
   const allowed=!!clock&&!clock.error&&clock.area?.provenance.source==='HRDPS'&&clock.area.provenance.synthetic===false&&Date.parse(clock.run)===Date.parse('2026-12-22T00:00:00Z')&&Date.parse(clock.area.provenance.run)===Date.parse(clock.run);
   field.disabled=!allowed;time.disabled=!allowed;
   if(!allowed){output.append(el('p','Select the retained December 22 HRDPS run in Provider forecast.'));return;}
   if(!valid){output.append(el('p','Select an HRDPS hour.'));return;}
   const matched=Array.from(time.options).find(o=>Date.parse(o.value)===Date.parse(valid));time.value=matched?.value??'';
   if(!matched){output.append(el('p','Unavailable: no qualified retained layer at this hour.'));return;}
   const selectedField=field.value,cutoffUtc=new Date().toISOString();
   output.append(el('p','Reading local cache…'));
   const query=new URLSearchParams({source:'hrdps',initialization:'2026-12-22T00:00:00+00:00',valid,revision:'m4-weather-v1',member:'deterministic',field:selectedField,level:selectedField==='WIND'?'AGL-10m':'AGL-2m',geometry:'hrdps-continental',region:'public-town-cells',cutoffUtc});
   try {
    let data:Area;
    if(selectedField==='TCDC'){
     const a=clock?.area;
     if(!a||clock.error||a.provenance.source!=='HRDPS'||a.provenance.synthetic||a.provenance.units!=='%'||Date.parse(clock.validUtc)!==Date.parse(valid))throw Error('Unavailable');
     data={key:{source:'hrdps',field:selectedField,valid},fullReceiptUtc:a.provenance.fullReceiptUtc,units:'%',cells:a.cells,sites:a.sites};
    }else{
    if(valid.includes('T03:'))throw Error('Unavailable');
    const response=await fetch(`/api/extensions/v1/m4_api/cache/area?${query}`,{signal:controller.signal,cache:'no-store'});
    if(!response.ok)throw Error('Unavailable');
    data=await response.json();
    }
    if(current!==generation)return;
    if(data.key?.source!=='hrdps'||data.key.field!==selectedField||Date.parse(data.key.valid)!==Date.parse(valid)||!Array.isArray(data.cells)||!data.sites||!Number.isFinite(Date.parse(data.fullReceiptUtc))||Date.parse(data.fullReceiptUtc)>Date.parse(cutoffUtc))throw Error('Invalid cache response');
    const expectedUnit=selectedField==='WIND'?'m/s':['RH','TCDC'].includes(selectedField)?'%':'K';
    if(data.units!==expectedUnit)throw Error('Unqualified units');
    output.replaceChildren(el('p',`${new Date(valid).toLocaleString('en-CA',{timeZone:'America/St_Johns'})} America/St_Johns · ${valid}`),el('p',`Legend: ${field.selectedOptions[0].text}; native nearest grid cells, not success probabilities.`));
    const table=document.createElement('table');table.append(el('caption','Public illustrative town comparison'));
    for(const name of ['stjohns','whitbourne']) {
     const p=data.cells.find(c=>c.index===data.sites[name]);if(!p||!Number.isFinite(p.lat)||!Number.isFinite(p.lon)||p.value!==null&&!Number.isFinite(p.value))throw Error('Missing town cell');
     const row=document.createElement('tr');row.append(el('th',name==='stjohns'?"St. John’s":'Whitbourne'),el('td',p.value===null?'Unknown':`${p.value.toFixed(3)} ${data.units}`),el('td',`${p.index} (${p.lat.toFixed(5)}, ${p.lon.toFixed(5)})`));table.append(row);
    }
    regional=[];
    if(selectedField!=='TCDC'){
     const params=new URLSearchParams({field:selectedField,valid,cutoff:cutoffUtc});
     const r=await fetch(`/api/extensions/v1/m4_hrdps/region?${params}`,{signal:controller.signal,cache:'no-store'}).catch(()=>null);
     if(current!==generation)return;
     if(r?.ok){const grid=await r.json();if(current!==generation)return;if(grid.source==='HRDPS'&&grid.field===selectedField&&grid.units===data.units&&Date.parse(grid.valid)===Date.parse(valid)&&Date.parse(grid.receipt)<=Date.parse(cutoffUtc)&&Array.isArray(grid.cells)&&grid.cells.every((c:any)=>Number.isFinite(c.lat)&&Number.isFinite(c.lon)&&(c.value===null||Number.isFinite(c.value))))regional=grid.cells;}
     const values=regional.flatMap(c=>c.value===null?[]:[c.value]);
     output.append(el('p',values.length?`Regional native samples · blue ${Math.min(...values).toFixed(2)} to amber ${Math.max(...values).toFixed(2)} ${data.units}. Dots show sampled native cell centers.`:'Regional samples unavailable. Town values remain available.'));
    }
    points=data;draw();
    output.append(table,el('p',`Initialization December 22 00:00 UTC; release unknown; local projection receipt ${data.fullReceiptUtc}. Query cutoff ${cutoffUtc}.`),el('p','This current retained replay uses a later cutoff than the historical M3 decision. Cloud sublevels unavailable; precipitation, fog and visibility unqualified.'));
   }catch {if(current===generation){points=undefined;regional=[];clear();output.replaceChildren(el('p','Unavailable: qualified local cache data are missing, expired or invalid. No replacement is fetched.'));}}
  }
  field.onchange=()=>{void render();};time.onchange=()=>{providerClock.pause();context.select({validUTC:time.value});const index=providerClock.times.findIndex(t=>Date.parse(t)===Date.parse(time.value));if(index>=0)void providerClock.select(index);};const stop=providerClock.subscribe(()=>{void render();});void providerClock.init().then(()=>{if(!disposed&&!providerClock.state)void render();});
  return ()=>{disposed=true;generation++;controller?.abort();stop();clear();context.app.removeEventListener('mapstate',draw);root.remove();};
 }});
}} satisfies Extension;
