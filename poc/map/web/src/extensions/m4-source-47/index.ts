import type {Extension} from '../api';
import {providerClock,local} from '../m3-clock/model';
export default {id:'m4-source-47',version:1,activate(context){return context.panel({id:'m4-source-47',title:'Historical aurora reports',group:'Replay',mount(host){
const root=document.createElement('section');root.style.cssText='line-height:1.6;overflow-wrap:anywhere';
root.innerHTML='<h2>Historical community reports</h2><p>Aurorasaurus historical CSV · retrospective context</p><label>Archive edition<select disabled><option>No qualified edition retained</option></select></label><label>Interval start UTC<input data-start type="datetime-local"></label><label>Interval end UTC<input data-end type="datetime-local"></label><button data-inspect>Inspect historical interval</button><p data-result role="status"></p><p>Positive reports, explicit negative reports and de-duplicated total are unknown. Silence cannot establish absence of aurora. Reporting density and observer selection bias limit interpretation.</p><p>Edition, licensed coverage, receipt, publication and source revision remain unverified. Retain a permitted aggregate with reviewed suppression of sparse groups and duplicate identities across editions and live reports. Precise locations and reporter identities must be excluded.</p><p data-clock></p><button data-back>Back to source catalogue</button>';
for(const e of root.querySelectorAll<HTMLElement>('label,input,select,button'))e.style.cssText='display:block;min-height:44px;max-width:100%;margin:8px 0';
const start=root.querySelector<HTMLInputElement>('[data-start]')!,end=root.querySelector<HTMLInputElement>('[data-end]')!,result=root.querySelector<HTMLElement>('[data-result]')!;
const clear=()=>{result.textContent='Coverage unknown. Select a historical interval to inspect evidence requirements.';};
start.oninput=end.oninput=clear;
root.querySelector<HTMLButtonElement>('[data-inspect]')!.onclick=()=>{
const a=Date.parse(start.value+'Z'),b=Date.parse(end.value+'Z');
result.textContent=Number.isFinite(a)&&Number.isFinite(b)&&b>a?'Requested UTC '+new Date(a).toISOString()+' to '+new Date(b).toISOString()+' · '+local(new Date(a).toISOString())+' to '+local(new Date(b).toISOString())+'. No qualified aggregate is available. Coverage and counts remain unknown.':'Choose a valid interval ending after its start.';
};
const off=providerClock.subscribe(s=>{root.querySelector('[data-clock]')!.textContent=s.validUtc?'Map forecast reference '+s.validUtc+'. Archive controls leave this hour unchanged.':'Map forecast hour unavailable.';});
root.querySelector<HTMLButtonElement>('[data-back]')!.onclick=()=>context.openPanel('m4-api');host.append(root);clear();return()=>{off();root.remove();};
}});}} satisfies Extension;
