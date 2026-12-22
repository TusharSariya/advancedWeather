import type {Extension} from '../api';
import {local} from '../m3-clock/model';
type Product={field:string;units:string|null;source:string;receipt:string;metadata:{time_coverage_start:string;time_coverage_end:string};site:{value:number|null;dqf:number|null}};
export default {id:'m4-source-08',version:1,activate(context){return context.panel({id:'m4-source-08',title:'GOES night diagnostics',group:'Satellite',mount(host){
 const root=document.createElement('section');root.style.cssText='overflow-wrap:anywhere;min-width:0';
 root.innerHTML='<h2>GOES night diagnostics</h2><p>Retained GOES-19 samples near St. John’s. Whitbourne coverage is unavailable.</p><label>Diagnostic<select aria-label="Night diagnostic"><option>Night microphysics</option><option>Optical depth</option></select></label><label>Retained scan<select aria-label="Night scan"></select></label><button>Inspect retained night inputs</button><p role="status"></p><div data-records></div><button data-back>Back to source catalogue</button>';
 host.append(root);for(const e of root.querySelectorAll<HTMLElement>('button,select'))e.style.cssText='min-height:44px;max-width:100%;display:block;margin:8px 0';
 const scan=root.querySelector<HTMLSelectElement>('[aria-label="Night scan"]')!,diagnostic=root.querySelector<HTMLSelectElement>('[aria-label="Night diagnostic"]')!,status=root.querySelector('[role=status]')!,records=root.querySelector('[data-records]')!;
 let products:Product[]=[],generation=0;
 const line=(text:string)=>{const p=document.createElement('p');p.textContent=text;records.append(p);};
 function render(){records.replaceChildren();status.textContent=diagnostic.selectedIndex===0?'Night microphysics unavailable. Matched recipe channels and scaling are missing.':'Optical depth unavailable. No qualified optical-depth retrieval or applicability mask is retained.';
 line(diagnostic.selectedIndex===0?'A night RGB requires its documented channel differences, matching acquisition times and display scaling. C13 alone cannot supply that recipe. Recipe metadata and additional channels are unavailable.':'Optical depth requires its own native retrieval, units and quality flags. Daylight applicability cannot be inferred from C13.');
 const chosen=products.filter(p=>p.metadata.time_coverage_start===scan.value);
 for(const field of ['CMI','ACM','HT']){const p=chosen.find(p=>p.field===field);if(!p){line(field+' missing for selected scan');continue;}
 line(field+' · '+(p.site.dqf===0&&p.site.value!==null?p.site.value+' '+(p.units??'categorical mask'):'Unavailable quality or value')+' · DQF '+(p.site.dqf??'unknown'));
 line('Scan '+local(p.metadata.time_coverage_start)+' to '+local(p.metadata.time_coverage_end)+' America/St_Johns · '+p.metadata.time_coverage_start);
 line('Receipt '+p.receipt+' · Source '+p.source);}
 line('NOAA GOES-R ABI. These infrared, categorical mask and top-height samples do not establish ground fog or a clear lower layer. Hidden layers remain unknown.');}
 root.querySelector('button')!.onclick=async()=>{const token=++generation;products=[];scan.replaceChildren();records.replaceChildren();status.textContent='Reading retained inputs…';try{const response=await fetch('/api/extensions/v1/m4_satellite/evidence');const data=await response.json();if(token!==generation)return;if(!response.ok||!Array.isArray(data.objects))throw Error();
 const seen=new Set<string>();for(const p of data.objects as Product[]){if(!['CMI','ACM','HT'].includes(p.field)||!p.site||!Number.isFinite(Date.parse(p.metadata?.time_coverage_start))||!Number.isFinite(Date.parse(p.metadata?.time_coverage_end))||!Number.isFinite(Date.parse(p.receipt))||p.units!==null&&typeof p.units!=='string'||typeof p.source!=='string'||p.site.value!==null&&!Number.isFinite(p.site.value))throw Error();const key=p.field+p.metadata.time_coverage_start;if(seen.has(key))throw Error();seen.add(key);}
 products=data.objects;for(const utc of [...new Set(products.map(p=>p.metadata.time_coverage_start))].sort()){const o=document.createElement('option');o.value=utc;o.textContent=local(utc)+' America/St_Johns';scan.append(o);}render();}catch{if(token===generation){products=[];scan.replaceChildren();records.replaceChildren();status.textContent='Retained inputs unavailable or expired. No download was attempted.';}}};
 scan.onchange=render;diagnostic.onchange=render;root.querySelector<HTMLButtonElement>('[data-back]')!.onclick=()=>context.openPanel('m4-api');render();return()=>{generation++;root.remove();};
 }})}} satisfies Extension;
