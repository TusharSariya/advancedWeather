import type {Extension} from '../api';
import {providerClock,local} from '../m3-clock/model';
import {reason,type Run} from './eligibility';
let decisionTime=new Date().toISOString().slice(0,19);
export default {id:'m4-source-02',version:1,activate(context){
return context.panel({id:'m4-source-02',title:'WeatherNext run readiness',group:'Forecast',mount(host){
host.innerHTML='<h2>WeatherNext run readiness</h2><p>Inspect the retained native member window before opening the map. The decision time stays fixed until you edit it.</p><label>WN3 window start UTC<input data-start type="datetime-local"></label><label>WN3 window end UTC<input data-end type="datetime-local"></label><label>Decision time UTC<input data-cutoff type="datetime-local" step="1"></label><button data-read>Inspect retained runs</button><p role="status"></p><div data-runs></div><button data-open disabled>Open eligible member map</button><button data-back>Back to source catalogue</button>';
host.style.overflowWrap='anywhere';
host.querySelectorAll<HTMLElement>('input,button').forEach(e=>e.style.cssText='display:block;width:100%;box-sizing:border-box;min-height:44px;margin:8px 0');
const start=host.querySelector<HTMLInputElement>('[data-start]')!,end=host.querySelector<HTMLInputElement>('[data-end]')!,cutoff=host.querySelector<HTMLInputElement>('[data-cutoff]')!,open=host.querySelector<HTMLButtonElement>('[data-open]')!,status=host.querySelector('[role=status]')!,list=host.querySelector('[data-runs]')!;
start.value='2026-12-23T01:00';end.value='2026-12-23T03:00';cutoff.value=decisionTime;
let generation=0,controller:AbortController|undefined,retained:Run|undefined;
const nav=document.querySelector<HTMLSelectElement>('select[aria-label="Explorer panel"]');
const ready=()=>!!nav?.querySelector('option[value="m4-wn3-display"]');
const sync=()=>{
 if(!retained){open.disabled=true;return;}
 const blocked=reason(retained,Date.parse(start.value+'Z'),Date.parse(end.value+'Z'),Date.parse(cutoff.value+'Z'));
 open.disabled=!!blocked||!ready();
 status.textContent=blocked??(ready()?'Eligible retained run. All 64 members cover the requested window.':'Eligible retained run. Member map is still loading.');
};
const observer=new MutationObserver(sync);
if(nav)observer.observe(nav,{childList:true,subtree:true});

const reset=()=>{generation++;controller?.abort();retained=undefined;open.disabled=true;list.replaceChildren();};
async function read(){
 reset();const token=generation;controller=new AbortController();status.textContent='Inspecting retained member evidence…';
 try{
 const response=await fetch('/api/extensions/v1/m4_wn3-display/members?valid=2026-12-23T01:00:00Z',{signal:controller.signal});
 const r:Run=await response.json();if(token!==generation)return;
 if(!response.ok||r.status!=='available')throw Error();
 const blocked=reason(r,Date.parse(start.value+'Z'),Date.parse(end.value+'Z'),Date.parse(cutoff.value+'Z'));
 status.textContent=blocked??'Eligible retained run. All 64 members cover the requested window.';
 for(const [label,value] of [['Initialization',r.initialization],['Provider release','Unknown'],['Success sentinel created',r.sentinelCreated??'Unknown'],['Complete receipt',r.receipt],['Revision',r.revision],['Readiness',r.readiness],['Retained valid hours',r.times.map(t=>t+' · '+local(t)).join(' / ')],['Expires',local(new Date(r.expires*1000).toISOString())]]){
 const p=document.createElement('p');p.textContent=label+' · '+value;list.append(p);
 }
 retained=r;sync();
 }catch{if(token===generation){status.textContent='Retained run unavailable. No run selected.';list.replaceChildren();open.disabled=true;}}
}
for(const e of [start,end,cutoff])e.oninput=()=>{decisionTime=cutoff.value;reset();status.textContent='Window or decision changed. Inspect retained runs again.';};
host.querySelector<HTMLButtonElement>('[data-read]')!.onclick=()=>void read();
open.onclick=()=>{sync();if(!open.disabled)context.openPanel('m4-wn3-display');};
host.querySelector<HTMLButtonElement>('[data-back]')!.onclick=()=>context.openPanel('m4-api');
void read();return ()=>{observer.disconnect();reset();};
}});
}} satisfies Extension;
