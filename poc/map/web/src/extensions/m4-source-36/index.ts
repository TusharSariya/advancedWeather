import type {Extension} from '../api';
import {providerClock,local} from '../m3-clock/model';
export default {id:'m4-source-36',version:1,activate(context){return context.panel({id:'m4-source-36',title:'Ferry crossings',group:'Trip',mount(host){
const root=document.createElement('section');root.style.cssText='line-height:1.6;overflow-wrap:anywhere';
root.innerHTML='<h2>Ferry crossing evidence</h2><p>Provincial ferries · no qualified sailing or terminal status is retained.</p><label>Crossing requirement<select data-needed><option>No crossing established</option><option>Crossing required by itinerary</option></select></label><label>Requested departure UTC<input data-start type="datetime-local"></label><label>Return deadline UTC<input data-end type="datetime-local"></label><button data-inspect>Inspect crossing requirements</button><p data-clock></p><p data-result role="status"></p><p>Terminal pair, direction, sailing, check-in, queue, service advisory and return sailing remain unknown. Schedule edition, effective season, modification, receipt, expiry and uncertainty are unavailable.</p><p>Retain a permitted terminal record and reviewed timetable with its original local timezone and exceptions. Check both directions and timely cancellation notices before confirming a round trip. A published timetable alone cannot confirm service.</p><button data-back>Back to source catalogue</button>';
root.querySelectorAll<HTMLElement>('input,select,button').forEach(e=>e.style.cssText='display:block;min-height:44px;max-width:100%;box-sizing:border-box;margin:8px 0');
const start=root.querySelector<HTMLInputElement>('[data-start]')!,end=root.querySelector<HTMLInputElement>('[data-end]')!,needed=root.querySelector<HTMLSelectElement>('[data-needed]')!,result=root.querySelector<HTMLElement>('[data-result]')!;
const clear=()=>{result.textContent=needed.selectedIndex===0?'Neither illustrative town establishes a ferry dependency. Confirm whether the actual itinerary requires a crossing.':'Round trip unconfirmed. No eligible outbound or return sailing can be selected from the local evidence.';};
root.querySelector<HTMLButtonElement>('[data-inspect]')!.onclick=()=>{
if(needed.selectedIndex===0){clear();return;}
const a=Date.parse(start.value+'Z'),b=Date.parse(end.value+'Z');
result.textContent=Number.isFinite(a)&&Number.isFinite(b)&&b>a?'Requested window '+local(new Date(a).toISOString())+' to '+local(new Date(b).toISOString())+' America/St_Johns. Round trip unconfirmed. Check-in and next eligible crossing remain unknown without qualified sailings.':'Choose a valid return deadline after departure.';
};
needed.onchange=start.oninput=end.oninput=clear;
const off=providerClock.subscribe(s=>{root.querySelector('[data-clock]')!.textContent=s.validUtc&&Number.isFinite(Date.parse(s.validUtc))?'Map forecast reference '+s.validUtc+' · '+local(s.validUtc)+'. Crossing times are inspected separately.':'Map forecast hour unavailable.';});
root.querySelector<HTMLButtonElement>('[data-back]')!.onclick=()=>context.openPanel('m4-api');host.append(root);clear();return()=>{off();root.remove();};
}});}} satisfies Extension;
