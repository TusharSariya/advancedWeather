import type {Extension} from '../api';
import {providerClock,local} from '../m3-clock/model';
export default {id:'m4-source-24',version:1,activate(context){
return context.panel({id:'m4-source-24',title:'Solar wind drivers',group:'Aurora',mount(host){
 const root=document.createElement('section');root.style.cssText='line-height:1.6;overflow-wrap:anywhere';
 root.innerHTML='<h2>Solar wind drivers</h2><p>NOAA upstream measurements. No qualified magnetic and plasma pair is retained locally.</p><label>Measurement<select aria-label="Solar wind measurement"><option>Speed · km/s</option><option>Density · particles/cm³</option><option>Field strength · nT</option><option>Signed Bz · nT</option></select></label><p data-detail></p><p data-clock></p><label>Setup instant UTC<input aria-label="Solar wind setup UTC" type="datetime-local" value="2026-12-22T15:10"></label><button data-inspect>Inspect measurement availability</button><p role="status"></p><p>Spacecraft, active source, frame, measurement time, receipt, revision, quality and age are unknown. Propagated arrival and lag to setup are unavailable. Telemetry gaps must break the trace.</p><button data-back>Back to source catalogue</button>';
 for(const e of root.querySelectorAll<HTMLElement>('select,input,button'))e.style.cssText='min-height:44px;max-width:100%;display:block;margin:8px 0';
 const select=root.querySelector('select')!,setup=root.querySelector('input')!,status=root.querySelector('[role=status]')!;
 function render(){status.textContent='Unavailable. No qualified local sample.';root.querySelector('[data-detail]')!.textContent=select.selectedIndex===3?'Bz requires a named magnetic frame and its signed native value. Unknown frame prevents plotting.':'A measurement requires its native units, spacecraft identity and complete receipt. No series is available.';}
 select.onchange=render;setup.oninput=render;
 root.querySelector<HTMLButtonElement>('[data-inspect]')!.onclick=()=>{const date=new Date(setup.value+'Z');status.textContent=Number.isFinite(date.getTime())?'No qualified local sample for setup '+date.toISOString()+' · '+local(date.toISOString())+'. Measurement age and propagation lag remain unknown.':'Choose a valid UTC setup instant.';};
 const off=providerClock.subscribe(s=>{root.querySelector('[data-clock]')!.textContent=s.validUtc?'Map forecast reference '+s.validUtc+' · '+local(s.validUtc)+'. Solar wind measurement time is unavailable.':'Map forecast reference unavailable.';});
 root.querySelector<HTMLButtonElement>('[data-back]')!.onclick=()=>context.openPanel('m4-api');
 host.append(root);render();return()=>{off();root.remove();};
}});}} satisfies Extension;
