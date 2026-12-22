import type { Extension } from '../api';
import { sources } from './model';
export default {id:'m4-optics',version:1,activate(context){
 return context.panel({id:'m4-optics',title:'Optical conditions',group:'Trip',mount(host){
 const root=document.createElement('section'); root.style.overflowWrap='anywhere';
 const h=document.createElement('h2'); h.textContent='Optical conditions: source qualification';
 const note=document.createElement('p'); note.textContent='Inspect retained astronomy codes below. Seeing, transparency, cloud and smoke remain separate. Forecast skill unmeasured.';
 const label=document.createElement('label'); label.textContent='Inspect optical source ';
 const select=document.createElement('select'); select.setAttribute('aria-label','Optical source'); select.style.maxWidth='100%';
 for(const s of sources){const o=document.createElement('option');o.value=s.id;o.textContent=s.name;select.append(o);}
 label.append(select);
 const output=document.createElement('div'); output.setAttribute('aria-live','polite');
 const render=()=>{const s=sources.find(s=>s.id===select.value)!;output.replaceChildren();for(const text of [s.status,`Fields: ${s.fields}`,`Vertical support: ${s.level}`,`Units: ${s.unit}`,s.note,'Initialization, release, complete receipt, validity, quality and freshness: unknown until a retained sample is qualified.','St. John’s (47.56, −52.71) and Whitbourne (47.42, −53.55): no shared optical validity hour available. No comparison inferred from the M3 cloud baseline.']){const p=document.createElement('p');p.textContent=text;output.append(p);}};
 select.onchange=()=>{output.hidden=false;render();};const button=document.createElement('button');button.textContent='Read retained astronomy evidence';
 const evidence=document.createElement('div');evidence.setAttribute('aria-live','polite');const abort=new AbortController();
 button.onclick=async()=>{evidence.textContent='Reading local cache…';try{const response=await fetch('/api/extensions/v1/m4_optics/evidence',{signal:abort.signal});if(!response.ok)throw Error();const data=await response.json();evidence.replaceChildren();const add=(text:string)=>{const p=document.createElement('p');p.textContent=text;evidence.append(p);};if(select.value==='astronomy')output.hidden=true;add(data.attribution);add('Historical raw categorical evidence. No calibrated seeing quality or physical units inferred. Provider release unknown.');for(const row of data.rows){add(`${row.field} · ${row.parameter} · ${row.level} · ${row.units}`);add(`Initialization ${row.initialization}; complete receipt ${row.receipt}; valid ${new Date(row.valid).toLocaleString('en-CA',{timeZone:'America/St_Johns'})} America/St_Johns`);for(const point of row.points)add(`${point.site}: raw code ${point.value} (native cell ${point.index})`);}}catch{if(!abort.signal.aborted)evidence.textContent='Retained astronomy missing, expired or unqualified. No provider refresh performed.';}};
 root.append(h,note,label,output,button,evidence);host.append(root);render();return()=>{abort.abort();root.remove();};
 }});
}} satisfies Extension;
