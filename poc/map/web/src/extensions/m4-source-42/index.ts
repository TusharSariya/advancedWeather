import type {Extension} from '../api';
import {readEvidence,selectScan} from '../m4-source-07/model';
export default {id:'m4-source-42',version:1,activate(context){
 return context.panel({id:'m4-source-42',title:'GOES archive scans',mount(host){
 const root=document.createElement('section');root.style.overflowWrap='anywhere';
 root.innerHTML='<h2>Retained GOES archive</h2><p>NOAA GOES-19 ABI. Three historical samples near St. John’s. Whitbourne is outside their coverage. Lower clouds remain unknown.</p><button>Read local archive</button><label>Scan interval<select aria-label="Archive scan interval"></select></label><div aria-live="polite"></div><button data-back>Back to catalogue</button>';
 host.append(root);const picker=root.querySelector('select')!,out=root.querySelector('div')!;
 let groups=new Map<string,any[]>(),generation=0;
 const local=(s:string)=>new Date(s).toLocaleString('en-CA',{timeZone:'America/St_Johns'})+' America/St_Johns';
 function render(){out.replaceChildren();const rows=groups.get(picker.value)||[];
 for(const field of ['CMI','ACM','HT']){
 const matches=rows.filter(p=>p.field===field),p=matches[0],box=document.createElement('article'),title=document.createElement('h3');title.textContent=field;box.append(title);
 const valid=matches.length===1&&p.metadata.platform_ID==='G19'&&p.metadata.time_coverage_start===picker.value&&Date.parse(p.metadata.time_coverage_end)>Date.parse(picker.value)&&p.grid_5x5?.flat().length===25&&p.quality?.flag_meanings;
 const text=document.createElement('p');text.textContent=valid?`Scan ${local(picker.value)} to ${local(p.metadata.time_coverage_end)}. Created ${local(p.metadata.date_created)}. Received ${local(p.receipt)}. ${p.units}. 5 × 5 native cells. Generation ${new URL(p.source).searchParams.get('generation')||'unknown'}. SHA-256 ${p.sha256}. Quality ${p.quality.flag_meanings}`:'Product missing or mismatched. Diagnostic unavailable.';box.append(text);
 const open=document.createElement('button');open.textContent='Open '+field+' scan';open.disabled=!valid;open.onclick=()=>{selectScan(picker.value,field);context.openPanel('m4-source-07');};box.append(open);out.append(box);
 }}
 picker.onchange=render;
 const read=async()=>{const token=++generation;groups.clear();picker.replaceChildren();out.textContent='Reading local archive…';try{const d=await readEvidence();if(token!==generation)return;
 if(!Array.isArray(d.objects))throw Error();for(const p of d.objects){const start=p.metadata?.time_coverage_start;if(!Number.isFinite(Date.parse(start)))throw Error();const rows=groups.get(start)||[];rows.push(p);groups.set(start,rows);}
 for(const start of [...groups.keys()].sort()){const o=document.createElement('option');o.value=start;o.textContent=local(start)+' · '+start+' · '+groups.get(start)!.length+'/3 products';picker.append(o);}render();
 }catch{if(token===generation){groups.clear();picker.replaceChildren();out.textContent='Archive unavailable. Check retained records and expiry.';}}};
 root.querySelector('button')!.onclick=()=>void read();root.querySelector<HTMLButtonElement>('[data-back]')!.onclick=()=>context.openPanel('m4-api');void read();return()=>{generation++;root.remove();};
 }});
}} satisfies Extension;
