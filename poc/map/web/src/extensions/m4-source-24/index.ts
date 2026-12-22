import type {Extension} from '../api';
import {local} from '../m3-clock/model';
export default {id:'m4-source-24',version:1,activate(context){
return context.panel({id:'m4-source-24',title:'Solar wind drivers',group:'Aurora',mount(host){
 const root=document.createElement('section');root.style.cssText='line-height:1.6;overflow-wrap:anywhere';
 root.innerHTML='<h2>Solar wind drivers</h2><p>NOAA upstream measurements. Historical replay. Propagated arrival and local aurora visibility remain unknown.</p><label>Measurement<select aria-label="Solar wind measurement"><option>Speed · km/s</option><option>Density · particles/cm³</option><option>Field strength · nT</option><option>Signed Bz GSM · nT</option></select></label><label>Setup instant UTC<input aria-label="Solar wind setup UTC" type="datetime-local" value="2026-12-22T17:28"></label><button data-read>Read retained measurements</button><p role="status"></p><div data-output></div><button data-back>Back to source catalogue</button>';
 for(const e of root.querySelectorAll<HTMLElement>('select,input,button'))e.style.cssText='min-height:44px;max-width:100%;display:block;margin:8px 0';
 const select=root.querySelector('select')!,setup=root.querySelector('input')!,status=root.querySelector('[role=status]')!,out=root.querySelector<HTMLElement>('[data-output]')!;
 let generation=0,records:any[]=[];
 const text=(s:string)=>{const p=document.createElement('p');p.textContent=s;out.append(p);};
 function draw(){
  out.replaceChildren();if(!records.length)return;
  const [part,field,unit]=[['wind','proton_speed','km/s'],['wind','proton_density','particles/cm³'],['mag','bt','nT'],['mag','bz_gsm','nT']][select.selectedIndex];
  const target=Date.parse(setup.value+'Z');
  const valid=(p:any)=>{const v=p[part]?.values?.[field],flags=Object.values(p[part]?.flags??{});return typeof v==='number'&&Number.isFinite(v)&&flags.length>0&&flags.every(f=>f===0)&&target-Date.parse(p.utc)>=0&&target-Date.parse(p.utc)<=3600000;};
  text('Trace uses active records with zero native quality flags. Missing flags, gaps over two minutes, source changes and samples over 60 minutes before setup break the trace. The 60-minute limit is an application display rule.');
  const svg=document.createElementNS('http://www.w3.org/2000/svg','svg');svg.setAttribute('viewBox','0 0 320 140');svg.setAttribute('role','img');svg.setAttribute('aria-label','Retained solar wind time series');svg.style.width='100%';
  const times=records.map(p=>Date.parse(p.utc)),values=records.filter(valid).map(p=>p[part].values[field]);
  const low=Math.min(...values),high=Math.max(...values),start=Math.min(...times),end=Math.max(...times);
  let previous:any;let count=0;
  for(const p of [...records].reverse()){
   if(!valid(p)){previous=undefined;continue;}
   const x=10+300*(Date.parse(p.utc)-start)/Math.max(1,end-start),y=125-110*(p[part].values[field]-low)/Math.max(1,high-low);
   if(previous&&p.source===previous.source&&Date.parse(p.utc)-previous.time<=120000){const l=document.createElementNS(svg.namespaceURI,'line');for(const [k,v] of Object.entries({x1:previous.x,y1:previous.y,x2:x,y2:y,stroke:'#66c9ed'}))l.setAttribute(k,String(v));svg.append(l);}
   const dot=document.createElementNS(svg.namespaceURI,'circle');dot.setAttribute('cx',String(x));dot.setAttribute('cy',String(y));dot.setAttribute('r','2');dot.setAttribute('fill','#66c9ed');svg.append(dot);previous={x,y,time:Date.parse(p.utc),source:p.source};count++;
  }
  out.append(svg);text(count?count+' qualified plotted samples · '+low+' to '+high+' '+unit:'No qualified samples within the display age limit.');
  const picker=document.createElement('select');picker.setAttribute('aria-label','Solar wind timestamp');picker.style.maxWidth='100%';picker.style.minHeight='44px';
  records.forEach((p,i)=>{const o=document.createElement('option');o.value=String(i);o.textContent=local(p.utc)+' · '+p.source;picker.append(o);});
  const detail=document.createElement('p');out.append(picker,detail);
  const inspect=()=>{const p=records[Number(picker.value)];detail.textContent=p.utc+' · '+p.source+' · '+field+' '+String(p[part]?.values?.[field]??'Missing')+' '+unit+' · lag to setup '+((target-Date.parse(p.utc))/60000).toFixed(1)+' minutes · native flags '+JSON.stringify(p[part]?.flags)+' · '+(valid(p)?'Eligible for trace':'Withheld from trace');};picker.onchange=inspect;inspect();
 }
 async function read(){
  const token=++generation;records=[];out.replaceChildren();const target=new Date(setup.value+'Z');if(!Number.isFinite(target.getTime())){status.textContent='Choose a valid UTC setup instant.';return;}
  status.textContent='Reading local measurements…';
  try{const r=await fetch('/api/extensions/v1/m4_aurora/guidance?'+new URLSearchParams({cutoff:new Date().toISOString(),target:target.toISOString()}));const d=await r.json();if(token!==generation)return;
   if(!r.ok||!Array.isArray(d.pairs)||d.pairs.some((p:any)=>!Number.isFinite(Date.parse(p.utc))||typeof p.source!=='string'))throw Error();
   records=d.pairs;status.textContent=records.length?'Retained paired measurements · '+records.length+' shown of '+d.pairCount:'No paired measurements available.';
   draw();for(const k of ['mag','wind'])text(k+' receipt '+(d.products[k].receipt??'Unknown')+' · digest '+(d.products[k].digest??'Unknown'));
  }catch{if(token===generation){records=[];out.replaceChildren();status.textContent='Local measurements unavailable. No provider request was made.';}}
 }
 select.onchange=draw;setup.oninput=()=>{generation++;records=[];out.replaceChildren();status.textContent='Setup changed. Read measurements again.';};
 root.querySelector<HTMLButtonElement>('[data-read]')!.onclick=()=>void read();
 root.querySelector<HTMLButtonElement>('[data-back]')!.onclick=()=>context.openPanel('m4-api');host.append(root);void read();
 return()=>{generation++;root.remove();};
}});}} satisfies Extension;
