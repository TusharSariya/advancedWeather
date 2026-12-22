import type { Extension } from '../api';
import { providerClock } from '../m3-clock/model';
import { panel, textElement as el } from '../kit/primitives';

type Area={key:{source:string;field:string;valid:string};fullReceiptUtc:string;units:string;cells:{index:number;lat:number;lon:number;value:number|null}[];sites:Record<string,number>};
export default {id:'m4-hrdps',version:1,activate(context) {
 return context.panel({id:'m4-hrdps',title:'HRDPS weather layers',group:'Weather',mount(host) {
  const root=panel('HRDPS weather layers','Real local cache · Data Source: Environment and Climate Change Canada');
  const field=document.createElement('select'); field.setAttribute('aria-label','HRDPS weather field');
  for(const [value,title] of [['TMP','Temperature · K'],['DPT','Dew point · K'],['RH','Relative humidity · %'],['WIND','Wind speed · m/s']]) field.add(new Option(title,value));
  const time=document.createElement('select');time.setAttribute('aria-label','HRDPS valid hour');
  for(const hour of ['00','01','02'])time.add(new Option(`December 23 ${hour}:00 UTC`,`2026-12-23T${hour}:00:00Z`));
  const output=el('div','');output.setAttribute('aria-live','polite');root.append(field,time,output);host.append(root);
  let generation=0, controller:AbortController|undefined;
  async function render() {
   const current=++generation;controller?.abort();controller=new AbortController();output.replaceChildren();
   const valid=context.getSelection().validUTC;
   if(!valid){output.append(el('p','Select an HRDPS hour.'));return;}
   const matched=Array.from(time.options).find(o=>Date.parse(o.value)===Date.parse(valid));time.value=matched?.value??'';
   if(!matched){output.append(el('p','Unavailable: no qualified retained layer at this hour.'));return;}
   const selectedField=field.value,cutoffUtc=new Date().toISOString();
   output.append(el('p','Reading local cache…'));
   const query=new URLSearchParams({source:'hrdps',initialization:'2026-12-22T00:00:00+00:00',valid,revision:'m4-weather-v1',member:'deterministic',field:selectedField,level:selectedField==='WIND'?'AGL-10m':'AGL-2m',geometry:'hrdps-continental',region:'public-town-cells',cutoffUtc});
   try {
    const response=await fetch(`/api/extensions/v1/m4_api/cache/area?${query}`,{signal:controller.signal,cache:'no-store'});
    if(!response.ok)throw Error('Unavailable');
    const data:Area=await response.json();
    if(current!==generation)return;
    if(data.key?.source!=='hrdps'||data.key.field!==selectedField||Date.parse(data.key.valid)!==Date.parse(valid)||!Array.isArray(data.cells)||!data.sites||!Number.isFinite(Date.parse(data.fullReceiptUtc))||Date.parse(data.fullReceiptUtc)>Date.parse(cutoffUtc))throw Error('Invalid cache response');
    const expectedUnit=selectedField==='WIND'?'m/s':selectedField==='RH'?'%':'K';
    if(data.units!==expectedUnit)throw Error('Unqualified units');
    output.replaceChildren(el('p',`${new Date(valid).toLocaleString('en-CA',{timeZone:'America/St_Johns'})} America/St_Johns · ${valid}`),el('p',`Legend: ${field.selectedOptions[0].text}; native nearest grid cells, not success probabilities.`));
    const table=document.createElement('table');table.append(el('caption','Public illustrative town comparison'));
    for(const name of ['stjohns','whitbourne']) {
     const p=data.cells.find(c=>c.index===data.sites[name]);if(!p||!Number.isFinite(p.lat)||!Number.isFinite(p.lon)||p.value!==null&&!Number.isFinite(p.value))throw Error('Missing town cell');
     const row=document.createElement('tr');row.append(el('th',name==='stjohns'?"St. John’s":'Whitbourne'),el('td',p.value===null?'Unknown':`${p.value.toFixed(3)} ${data.units}`),el('td',`${p.index} (${p.lat.toFixed(5)}, ${p.lon.toFixed(5)})`));table.append(row);
    }
    output.append(table,el('p',`Initialization December 22 00:00 UTC; release unknown; local projection receipt ${data.fullReceiptUtc}. Query cutoff ${cutoffUtc}.`),el('p','This current retained replay uses a later cutoff than the historical M3 decision. Cloud sublevels unavailable; precipitation, fog and visibility unqualified.'));
   }catch {if(current===generation)output.replaceChildren(el('p','Unavailable: qualified local cache data are missing, expired or invalid. No replacement is fetched.'));}
  }
  field.onchange=()=>{void render();};time.onchange=()=>{context.select({validUTC:time.value});const index=providerClock.times.findIndex(t=>Date.parse(t)===Date.parse(time.value));if(index>=0)void providerClock.select(index);};const stop=context.subscribe(()=>{void render();});void render();
  return ()=>{generation++;controller?.abort();stop();root.remove();};
 }});
}} satisfies Extension;
