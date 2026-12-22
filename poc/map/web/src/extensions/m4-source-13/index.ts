import type {Extension} from '../api';
export default {id:'m4-source-13',version:1,activate(context){
return context.panel({id:'m4-source-13',title:'Historical station records',group:'Replay',mount(host){
const root=document.createElement('section');root.style.cssText='overflow-wrap:anywhere;line-height:1.6';
root.innerHTML=`<h2>Historical station records</h2><p>NOAA GHCNh and legacy ISD · retrospective evaluation</p>
<label>Archive<select data-archive aria-label="Archive"><option>GHCNh v1.1.0 PSV</option><option>Legacy full ISD</option></select></label>
<label>Historical station<input data-station placeholder="Enter archive station identifier"></label>
<label>Interval start UTC<input data-start type="datetime-local" value="2026-12-21T00:00"></label>
<label>Interval end UTC<input data-end type="datetime-local" value="2026-12-22T00:00"></label>
<button data-check>Inspect historical coverage</button><div data-result role="status"></div><p data-contract></p>
<p>Observation series, QC flags, original readings, archive receipt, deduplicated count and missing hours are unavailable. No qualified station file has been retained. Unknown coverage cannot establish an observing outcome.</p>
<p>Historical records require source-specific quality interpretation, station lineage and receipt times. Records received after a decision must be excluded from its forecast inputs. Duplicate station-hours must be resolved before pairing.</p>
<button data-back>Back to source catalogue</button>`;
const archive=root.querySelector<HTMLSelectElement>('[data-archive]')!,station=root.querySelector<HTMLInputElement>('[data-station]')!,start=root.querySelector<HTMLInputElement>('[data-start]')!,end=root.querySelector<HTMLInputElement>('[data-end]')!,result=root.querySelector<HTMLElement>('[data-result]')!,contract=root.querySelector<HTMLElement>('[data-contract]')!;
for(const c of root.querySelectorAll<HTMLElement>('input,select,button'))c.style.cssText='display:block;min-height:44px;width:100%;box-sizing:border-box;margin:8px 0;background:#19353e;color:#edf6f6;border:1px solid #7895a2;border-radius:6px;padding:8px';
function clear(){result.textContent='Coverage unverified. Enter a station and interval to inspect the local readiness requirements.';contract.textContent=archive.selectedIndex===0?'GHCNh v1.1.0 documents visibility in kilometres with source-specific measurement and quality codes. Null semantics and station lineage remain unverified.':'Legacy full ISD uses its own visibility field and quality flags. Its sentinel and unit rules cannot be applied to GHCNh.';}
root.querySelector<HTMLButtonElement>('[data-check]')!.onclick=()=>{
const a=Date.parse(start.value+'Z'),b=Date.parse(end.value+'Z');
if(!/^[A-Za-z0-9-]{3,24}$/.test(station.value.trim())){result.textContent='Enter a station identifier using 3–24 letters, digits or hyphens.';return;}
if(!Number.isFinite(a)||!Number.isFinite(b)||b<=a){result.textContent='Choose a valid interval ending after its start.';return;}
const local=(t:number)=>new Date(t).toLocaleString('en-CA',{timeZone:'America/St_Johns'});
result.textContent=`${archive.value} · ${station.value.trim()} · ${start.value}Z to ${end.value}Z. America/St_Johns ${local(a)} to ${local(b)}. No qualified local archive is available for this query. Import and verify the bounded station archive through the approved source intake before displaying observations. No download requested.`;
};
for(const c of [archive,station,start,end])c.addEventListener('input',clear);
root.querySelector<HTMLButtonElement>('[data-back]')!.onclick=()=>context.openPanel('m4-api');clear();host.append(root);
return()=>root.remove();
}});
}} satisfies Extension;
