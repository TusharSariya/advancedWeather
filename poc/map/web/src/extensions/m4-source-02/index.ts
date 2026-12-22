import type {Extension} from '../api';
import {providerClock} from '../m3-clock/model';
export default {id:'m4-source-02',version:1,activate(context){
 return context.panel({id:'m4-source-02',title:'WeatherNext run readiness',group:'Forecast',mount(host){
 const root=document.createElement('section');root.style.cssText='overflow-wrap:anywhere;line-height:1.6';
 root.innerHTML='<h2>WeatherNext run readiness</h2><p>Check whether a retained run can cover setup through return.</p><label>Window start UTC<input aria-label="WN3 window start UTC" type="datetime-local"></label><label>Window end UTC<input aria-label="WN3 window end UTC" type="datetime-local"></label><button>Inspect retained runs</button><p role="status"></p><div data-runs></div><p>Run readiness, release and completed lead range must be verified before a forecast can be selected. A newer partial run cannot replace a complete eligible run.</p><button data-back>Back to source catalogue</button>';
 host.append(root);const inputs=root.querySelectorAll('input'),status=root.querySelector('[role=status]')!,list=root.querySelector('[data-runs]')!;
 for(const e of root.querySelectorAll<HTMLElement>('input,button'))e.style.cssText='display:block;width:100%;box-sizing:border-box;min-height:44px;margin:8px 0;background:#19353e;color:#fff;border:1px solid #7895a2;border-radius:6px;padding:8px';
 inputs[0].value=(providerClock.state?.validUtc||'2026-12-23T00:00:00Z').slice(0,16);
 inputs[1].value='2026-12-23T03:00';
 let generation=0,abort=new AbortController();
 async function read(){
 const token=++generation;abort.abort();abort=new AbortController();list.replaceChildren();
 const start=Date.parse(inputs[0].value+'Z'),end=Date.parse(inputs[1].value+'Z');
 if(!Number.isFinite(start)||!Number.isFinite(end)||end<=start){status.textContent='Choose an end after the start. No run selected.';return;}
 status.textContent='Inspecting local catalogue…';
 try{
 const response=await fetch('/api/extensions/v1/m4_api/layers',{signal:abort.signal});if(!response.ok)throw Error();
 const data=await response.json();if(token!==generation)return;
 if(data.version!==1||!Array.isArray(data.packages))throw Error();
 const candidates=data.packages.filter((p:{provenance?:{source?:string}})=>['WN3','WeatherNext 3'].includes(p.provenance?.source??''));
 status.textContent=candidates.length?'Retained candidates require readiness evidence. Selection withheld.':'No verified WeatherNext 3 run is retained. Selection unavailable.';
 for(const p of candidates){
 const box=document.createElement('article');box.style.cssText='border:1px solid #7895a2;border-radius:8px;padding:12px;margin:12px 0';
 const m=p.provenance;if(!m||!Array.isArray(p.nativeTimes))throw Error();
 const times=p.nativeTimes.map(Date.parse);if(times.some((t:number)=>!Number.isFinite(t)))throw Error();
 for(const [label,value] of [['Initialization',m.run],['Revision',m.revision],['Provider release',m.releaseUtc],['Complete receipt',m.fullReceiptUtc],['Readiness','Unknown in the current catalogue contract']]){
 const line=document.createElement('p');line.textContent=label+' · '+(value??'Unknown');box.append(line);}
 const span=document.createElement('p');span.textContent=times.length&&Math.min(...times)<=start&&Math.max(...times)>=end?'Listed timestamps span the requested window. Completeness and member continuity still need verification.':'Listed timestamps do not cover the requested window.';
 box.append(span);list.append(box);
 }
 const next=document.createElement('p');next.textContent='Required next step — qualify the real member extract and its readiness metadata in #460. Inspecting this catalogue does not fetch or replace a forecast.';list.append(next);
 }catch{if(token===generation&&!abort.signal.aborted){list.replaceChildren();status.textContent='Local catalogue unavailable. No run selected.';}}
 }
 root.querySelector('button')!.onclick=()=>void read();
 inputs.forEach(i=>i.onchange=()=>{generation++;abort.abort();list.replaceChildren();status.textContent='Window changed. Inspect retained runs again.';});
 root.querySelector<HTMLButtonElement>('[data-back]')!.onclick=()=>context.openPanel('m4-api');
 void read();return()=>{generation++;abort.abort();root.remove();};
 }});
}} satisfies Extension;
