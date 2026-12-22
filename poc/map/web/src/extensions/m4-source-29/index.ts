import type {Extension} from '../api';
import {providerClock,local} from '../m3-clock/model';
export default {id:'m4-source-29',version:1,activate(context){
return context.panel({id:'m4-source-29',title:'Community aurora reports',group:'Aurora',mount(host){
const root=document.createElement('section');root.style.cssText='line-height:1.6;overflow-wrap:anywhere';
root.innerHTML='<h2>Community aurora reports</h2><p>Aurorasaurus · coarse regional context</p><label>Requested report interval<select data-interval><option value="1">Previous hour</option><option value="3">Previous three hours</option><option value="6">Previous six hours</option></select></label><p data-window></p><p role="status">Unavailable. No permitted aggregate reports are retained.</p><dl><dt>Positive sightings</dt><dd>Unknown</dd><dt>Explicit negative reports</dt><dd>Unknown</dd><dt>Sample count and regional coverage</dt><dd>Unknown</dd><dt>Edition, receipt, age and uncertainty</dt><dd>Unknown</dd></dl><p>No reports does not establish an absence of aurora. Crowd density, cloud filtering and observer selection affect counts. Counts cannot establish visibility probabilities.</p><p>Enable a layer only after a reviewed local aggregate supplies permitted coarse regions, separate labels, UTC intervals, counts, edition and complete receipt. Precise locations and contributor identities are excluded.</p><button disabled>Show community layer</button><button data-back>Back to source catalogue</button>';
for(const e of root.querySelectorAll<HTMLElement>('select,button')){e.className='kit-control';e.style.cssText='min-height:44px;max-width:100%;display:block;margin:8px 0';}
const interval=root.querySelector<HTMLSelectElement>('[data-interval]')!,window=root.querySelector<HTMLElement>('[data-window]')!;
let valid='';
const render=()=>{if(!valid||!Number.isFinite(Date.parse(valid))){window.textContent='Select a forecast hour to inspect a requested report interval.';return;}const start=new Date(Date.parse(valid)-Number(interval.value)*3600000).toISOString();window.textContent='Requested eastern Newfoundland interval '+start+' to '+valid+' · '+local(start)+' to '+local(valid)+' America/St_Johns. This is a search window only. Report timestamps and coverage remain unknown.';};
interval.onchange=render;
const off=providerClock.subscribe(s=>{valid=s.validUtc;render();});
root.querySelector<HTMLButtonElement>('[data-back]')!.onclick=()=>context.openPanel('m4-api');
host.append(root);return()=>{off();root.remove();};
}});}} satisfies Extension;
