import type { Extension } from '../api';
import { subscribeProvider, local } from '../m3-clock/model';
export default { id:'m4-source-11', version:1, activate(context) {
 return context.panel({id:'m4-source-11',title:'FireWork smoke guidance',group:'Atmosphere',mount(host) {
  const root=document.createElement('section'); root.style.cssText='overflow-wrap:anywhere;line-height:1.6';
  const add=(tag:string,text:string)=>{const e=document.createElement(tag);e.textContent=text;root.append(e);return e;};
  add('h2','FireWork smoke guidance');
  add('p','Standalone FireWork merged into RAQDPS in June 2024. The retained availability review dated December 21, 2026 marks standalone FireWork retired. Older download specifications cannot enable a current forecast.');
  const mode=add('select','') as HTMLSelectElement; mode.setAttribute('aria-label','FireWork period'); mode.className='kit-control';mode.style.cssText='max-width:100%;min-height:44px';
  for(const [value,text,disabled] of [['archive','Historical archive',false],['current','Current FireWork unavailable — retired',true]] as const){const o=document.createElement('option');o.value=value;o.textContent=text;o.disabled=disabled;mode.append(o);}
  const label=add('label','Smoke field to inspect'); const field=document.createElement('select');field.setAttribute('aria-label','Smoke field');field.className='kit-control';field.style.cssText='max-width:100%;min-height:44px';label.append(field);
  for(const text of ['Surface PM2.5','Fire contribution to PM2.5','Column smoke / optical depth']){const o=document.createElement('option');o.textContent=text;field.append(o);}
  const explanation=add('p','');
  const explain=()=>{explanation.textContent=field.selectedIndex===0?'Surface PM2.5 requires a verified concentration unit, surface level and averaging interval. No eligible archived concentration is retained.':field.selectedIndex===1?'Fire contribution requires separately identified paired fields and compatible units, levels and valid times. No eligible pair is retained.':'Column smoke and optical depth require their own validated vertical support and units. Surface PM2.5 cannot establish column extinction.';};field.onchange=explain;explain();
  const selected=add('p','');let site:string|null=null;
  let time='No selected forecast hour';
  const render=()=>{selected.textContent=`Map context · ${site ?? 'No site selected'} · ${time}. No FireWork value is available for this context.`;};
  const offSite=context.subscribe(s=>{site=s.site;render();});
  const offClock=subscribeProvider(s=>{time=s.loading||s.error||!s.validUtc?'Forecast hour unavailable':`${s.validUtc} UTC · ${local(s.validUtc)} America/St_Johns`;render();});
  add('p','Archive unavailable. No retained qualified FireWork grid or archive-reading API exists. Source version, grid coverage, initialization, release, receipt, validity, age, quality and uncertainty remain unknown. No smoke layer has been added.');
  const inspect=add('button','Inspect cached source status') as HTMLButtonElement;inspect.className='kit-control';inspect.style.minHeight='44px';
  const result=add('p','');result.setAttribute('role','status');let generation=0;const abort=new AbortController();
  inspect.onclick=async()=>{const token=++generation;result.textContent='Inspecting local catalogue…';try{const r=await fetch('/api/extensions/v1/m4_api/layers',{signal:abort.signal});if(!r.ok)throw Error();const d=await r.json();const source=d.sources?.find((s:{product_id?:string})=>s.product_id==='firework');if(!source||typeof source.disposition!=='string')throw Error();if(token===generation&&!abort.signal.aborted)result.textContent=`Retained catalogue status · ${source.disposition}. Archived numeric evidence remains unavailable.`;}catch{if(token===generation&&!abort.signal.aborted)result.textContent='Local catalogue unavailable. Retry when the local service is available. No provider request occurred.';}};
  add('h3','Archive requirements');add('p','A permitted native grid, source version, receipt, parameter identifiers, units, vertical level, time statistic and missing-value mask are required before displaying historical smoke. Real archive verification stays open.');
  const back=add('button','Back to source catalogue') as HTMLButtonElement;back.className='kit-control';back.style.minHeight='44px';back.onclick=()=>context.openPanel('m4-api');host.append(root);
  return()=>{generation++;abort.abort();offSite();offClock();root.remove();};
 }});
}} satisfies Extension;
