import type {Extension} from '../api';
import {local} from '../m3-clock/model';
type Cell={row:number;col:number;lat:number;lon:number;ndsi:number|null;quality:number|null;flags:number|null;classCode:number|null;eligible:boolean;corners:number[][]};
type Snow={site:string;day:string;source:string;receipt:string;expires:number;digest:string;attribution:string;limitations:string;cells:Cell[];center:Cell};
export default {id:'m4-source-49',version:1,activate(context){return context.panel({id:'m4-source-49',title:'Snow and lighting context',group:'Lighting',mount(host){
host.innerHTML='<h2>Dated snow context</h2><p>Terra MODIS MOD10A1 collection 061 · native NDSI snow index 0–100. This index does not give snow depth or fractional cover.</p><label>Snow context site<select data-site><option value="st-johns">St. John’s</option><option value="whitbourne">Whitbourne</option></select></label><label>Snow acquisition day UTC<select data-day></select></label><p role="status"></p><div data-output></div><button data-light disabled>Inspect same-day lighting</button><p data-link></p><button data-back>Back to source catalogue</button>';
host.style.overflowWrap='anywhere';host.querySelectorAll<HTMLElement>('select,button').forEach(e=>e.style.cssText='display:block;min-height:44px;max-width:100%;margin:8px 0');
const site=host.querySelector<HTMLSelectElement>('[data-site]')!,day=host.querySelector<HTMLSelectElement>('[data-day]')!,out=host.querySelector<HTMLElement>('[data-output]')!,status=host.querySelector('[role=status]')!,light=host.querySelector<HTMLButtonElement>('[data-light]')!,link=host.querySelector('[data-link]')!;
for(const d of ['2025-01-01','2026-01-01','2025-08-01','2026-08-01','2026-02-14','2026-03-15','2026-02-01','2026-03-16','2026-03-21','2025-03-09'])day.add(new Option(d,d));
site.value=context.getSelection().site==='whitbourne'?'whitbourne':'st-johns';day.value=site.value==='whitbourne'?'2026-03-16':'2025-03-09';
let abort:AbortController|undefined,sectorAbort:AbortController|undefined,generation=0;
const text=(s:string)=>{const p=document.createElement('p');p.textContent=s;out.append(p);return p;};
async function read(){sectorAbort?.abort();abort?.abort();abort=new AbortController();const token=++generation;out.replaceChildren();light.disabled=true;link.textContent='Snow and lighting pairing unknown.';status.textContent='Reading retained snow…';
try{const r=await fetch('/api/extensions/v1/m4_lighting/snow?'+new URLSearchParams({site:site.value,day:day.value}),{signal:abort.signal});const d:Snow=await r.json();if(token!==generation)return;
if(!r.ok||d.site!==site.value||d.day!==day.value||d.cells.length!==2401||d.expires*1000<=Date.now())throw Error();
status.textContent='Retained '+d.source+' · '+d.day+' UTC';
text('Centre snow index '+(d.center.ndsi??'unknown')+' · retrieval QA '+(d.center.quality??'unknown')+' · '+(d.center.eligible?'eligible':'unknown snow context'));
text('QA 0 best, 1 good, 2 OK below the strict eligibility cutoff. Cloud, night and missing retrievals withhold snow context.');
const canvas=document.createElement('canvas');canvas.width=canvas.height=294;canvas.style.cssText='width:100%;max-width:294px';canvas.setAttribute('role','img');canvas.setAttribute('aria-label','Native MODIS snow grid');out.append(canvas);const ctx=canvas.getContext('2d')!;
for(const c of d.cells){ctx.fillStyle=c.eligible&&c.ndsi!==null?`hsl(195 60% ${20+c.ndsi*.7}%)`:'#626975';ctx.fillRect(c.col*6,c.row*6,6,6);}
text('Blue to white shows eligible NDSI 0–100. Grey means unknown or excluded. Native grid rows preserve the provider orientation.');
const label=document.createElement('label');label.textContent='Inspect snow pixel';const select=document.createElement('select');select.style.cssText='display:block;max-width:100%;min-height:44px';d.cells.forEach((c,i)=>select.add(new Option(`${c.row}, ${c.col}`,String(i))));select.value='1200';label.append(select);out.append(label);const point=text('');const inspect=()=>{const c=d.cells[Number(select.value)];point.textContent=`Pixel ${c.row}, ${c.col} · NDSI ${c.ndsi??'unknown'} · QA ${c.quality??'unknown'} · flags ${c.flags??'unknown'} · class ${c.classCode??'unknown'} · ${c.eligible?'eligible':'unknown context'} · native corners ${JSON.stringify(c.corners)}`;};select.onchange=inspect;inspect();
text('Receipt '+local(d.receipt)+' · observation age '+Math.max(0,(Date.now()-Date.parse(d.day+'T00:00:00Z'))/86400000).toFixed(1)+' days · expires '+local(new Date(d.expires*1000).toISOString()));text(d.attribution);text(d.limitations);text('Retained digest '+d.digest);
light.disabled=false;light.textContent='Inspect separate lighting sector';light.onclick=async()=>{
sectorAbort?.abort();const request=sectorAbort=new AbortController();link.textContent='Reading separate lighting sector…';
try{const response=await fetch('/api/extensions/v1/m4_lighting/sector?'+new URLSearchParams({site:d.site,product:'daily',day:'2026-01-01',bearing:'0'}),{signal:request.signal});const sector=await response.json();if(token!==generation||request.signal.aborted)return;
if(!response.ok||sector.site!==d.site||sector.product!=='daily'||sector.day!=='2026-01-01'||sector.bearing!==0||sector.units!=='nW/sr/cm²'||!Number.isFinite(sector.expires)||sector.expires*1000<=Date.now()||!(sector.mean===null||(typeof sector.mean==='number'&&Number.isFinite(sector.mean))))throw Error();
link.textContent='Separate daily radiance · 2026-01-01 UTC · north sector · '+(sector.mean??'unknown')+' '+sector.units+'. Snow pairing remains unknown because dates or qualified spatial support do not match.';
}catch{if(token===generation&&!request.signal.aborted)link.textContent='Lighting unavailable. Snow pairing remains unknown.';}
};
link.textContent='Same-day lighting remains unknown. The retained clear centre examples have no matching daily radiance record. No brightness adjustment is applied.';
}catch{if(token===generation){out.replaceChildren();status.textContent='Snow unavailable. Retained record missing, expired or invalid.';}}}
site.onchange=()=>{context.select({site:site.value});void read();};day.onchange=()=>void read();host.querySelector<HTMLButtonElement>('[data-back]')!.onclick=()=>context.openPanel('m4-api');void read();return()=>{generation++;sectorAbort?.abort();abort?.abort();};
}});}} satisfies Extension;
