import type {Extension} from '../api';
import {providerClock} from '../m3-clock/model';
export default {id:'m4-source-12',version:1,activate(context){
 return context.panel({id:'m4-source-12',title:'METAR and TAF',group:'Stations',mount(host){
 const root=document.createElement('section');root.style.cssText='line-height:1.6;overflow-wrap:anywhere';
 root.innerHTML='<h2>Airport reports and forecasts</h2><p>Aviation Weather Center · CYYT airport context</p><label>Report type<select aria-label="Aviation report type"><option>METAR observation</option><option>TAF forecast</option></select></label><p data-time></p><p data-role></p><p role="status"></p><dl><dt>METAR observed visibility and ceiling</dt><dd>Unavailable</dd><dt>TAF forecast intervals and changes</dt><dd>Unavailable</dd><dt>Station coordinates and distance</dt><dd>Unverified for this source</dd><dt>Release, receipt and quality flags</dt><dd>Unknown</dd></dl><button data-read>Inspect retained aviation evidence</button><p>Airport visibility cannot establish conditions at St. John’s or Whitbourne. Original visibility units and bounds must be retained when reports become available.</p><button data-back>Back to source catalogue</button>';
 host.append(root);root.querySelectorAll<HTMLElement>('button,select').forEach(e=>e.style.cssText='min-height:44px;max-width:100%;background:#19353e;color:#edf6f6;border:1px solid #7895a2;border-radius:6px;padding:8px');
 const status=root.querySelector('[role=status]')!,role=root.querySelector('[data-role]')!,select=root.querySelector('select')!;
 const describe=()=>{role.textContent=select.selectedIndex===0?'METAR records an observation instant. Visibility bounds, cloud layers, ceiling and corrections require a qualified native report.':'TAF describes a forecast. Issue time, validity intervals and amendments remain separate from METAR observations. Expired forecasts provide no current observed value.';};select.onchange=describe;describe();
 const off=providerClock.subscribe(s=>{root.querySelector('[data-time]')!.textContent=s.validUtc?'Forecast reference '+s.validUtc+' · '+new Date(s.validUtc).toLocaleString('en-CA',{timeZone:'America/St_Johns'})+' America/St_Johns':'Forecast reference unavailable';});
 let abort:AbortController|undefined,generation=0;
 async function read(){const token=++generation;abort?.abort();abort=new AbortController();status.textContent='Reading local aviation readiness…';
 try{const response=await fetch('/api/extensions/v1/m4_observations/evidence',{signal:abort.signal,cache:'no-store'});if(!response.ok)throw Error();const data=await response.json();if(token!==generation)return;const source=data.sources?.find((s:{id:string})=>s.id==='aviation');if(data.version!==1||!source||typeof source.reason!=='string')throw Error();
 status.textContent=source.status==='blocked'?'Unavailable · '+source.reason:'Native aviation rendering unavailable. A qualified METAR and TAF interface is required.';
 }catch{if(token===generation)status.textContent='Local aviation evidence unavailable. Retry the local inspection when storage is available.';}}
 root.querySelector<HTMLButtonElement>('[data-read]')!.onclick=()=>void read();root.querySelector<HTMLButtonElement>('[data-back]')!.onclick=()=>context.openPanel('m4-api');void read();
 return()=>{generation++;abort?.abort();off();root.remove();};
 }});
}} satisfies Extension;
