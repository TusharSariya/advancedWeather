import type {Extension} from '../api';
import {providerClock,local} from '../m3-clock/model';
export default {id:'m4-source-25',version:1,activate(context){return context.panel({id:'m4-source-25',title:'SWPC forecast bulletins',group:'Aurora',mount(host){
const root=document.createElement('section');root.style.cssText='line-height:1.6;overflow-wrap:anywhere';
root.innerHTML=`<h2>Geomagnetic forecast bulletins</h2><p>NOAA SWPC · regional planning context. Retained planetary guidance. Local visibility remains unknown.</p><label>Bulletin product<select data-product><option>Three-day forecast</option><option>27-day outlook</option></select></label><label>Setup UTC<input data-time type="datetime-local"></label><button data-use>Use map forecast time</button><label>Decision cutoff UTC<input data-cutoff type="datetime-local"></label><button data-read>Read retained bulletin</button><div data-evidence></div><p data-clock></p><p data-description></p><p role="status" data-result></p><p>Issue and receipt are distinct. The selected decision cutoff stays fixed until edited. Bulletin initialization and first publication remain unknown.</p><button data-back>Back to source catalogue</button>`;
root.querySelectorAll<HTMLElement>('select,input,button').forEach(e=>{e.style.cssText='display:block;min-height:44px;max-width:100%;box-sizing:border-box';e.classList.add('kit-control');});
const product=root.querySelector<HTMLSelectElement>('[data-product]')!,time=root.querySelector<HTMLInputElement>('[data-time]')!,result=root.querySelector('[data-result]')!;
let generation=0;const output=root.querySelector<HTMLElement>("[data-evidence]")!,cutoff=root.querySelector<HTMLInputElement>("[data-cutoff]")!;cutoff.value=new Date().toISOString().slice(0,16);
function render(){generation++;output.replaceChildren();root.querySelector('[data-description]')!.textContent=product.selectedIndex===0?'Three-day guidance needs the original three-hour Kp interval. Setup on a boundary belongs to the next interval.':'The 27-day outlook uses daily planetary A and largest planetary K forecasts. Daily maxima do not supply a three-hour Kp bin.';const t=Date.parse(time.value+'Z');result.textContent=Number.isFinite(t)?`Requested setup ${new Date(t).toISOString()} · ${local(new Date(t).toISOString())}. Read the retained edition for this setup.`:'Choose a valid UTC setup time. Guidance remains unavailable.';}
product.onchange=time.oninput=cutoff.oninput=render;
root.querySelector<HTMLButtonElement>('[data-read]')!.onclick=async()=>{
 const token=++generation;output.replaceChildren();
 const line=(text:string)=>{const p=document.createElement('p');p.textContent=text;output.append(p);};
 try{
  const target=new Date(time.value+'Z').toISOString(),decision=new Date(cutoff.value+'Z').toISOString();
  const response=await fetch('/api/extensions/v1/m4_aurora/guidance?'+new URLSearchParams({cutoff:decision,target}));
  const data=await response.json();if(token!==generation)return;
  if(!response.ok)throw Error();
  const p=data.products[product.selectedIndex===0?'threeDay':'outlook'];
  if(p.status!=='retained guidance'){line('Bulletin unavailable at this decision cutoff. '+p.reason);return;}
  if(!Array.isArray(p.bins)||!p.bins.length||Date.parse(p.receipt)>Date.parse(decision)||Date.parse(p.issued)>Date.parse(decision))throw Error();
  line('Issued '+p.issued+' · '+local(p.issued));
  line('Received '+p.receipt+' · SHA-256 '+p.digest);
  line('Age at setup '+((Date.parse(target)-Date.parse(p.issued))/3600000).toFixed(2)+' hours. Forecast guidance, no observed local outcome.');
  const bin=p.bins.find((b:any)=>Date.parse(b.start)<=Date.parse(target)&&Date.parse(target)<Date.parse(b.end));
  line(bin?'Applicable interval '+bin.start+' to '+bin.end:'Setup outside retained bulletin coverage. No guidance applies.');
  if(bin)line((product.selectedIndex===0?'Three-hour Kp ':'Daily largest Kp ')+bin.kp+(product.selectedIndex===1?' · A index '+bin.aIndex+' · Radio flux '+bin.radioFlux+' sfu':''));
  const list=document.createElement('details'),summary=document.createElement('summary');summary.textContent='All retained intervals';list.append(summary);
  for(const b of p.bins){if(!Number.isFinite(b.kp)||b.kp<0||b.kp>9||!(Date.parse(b.start)<Date.parse(b.end)))throw Error();const row=document.createElement('p');row.textContent=local(b.start)+' to '+local(b.end)+' · Kp '+b.kp;list.append(row);}
  output.append(list);
 }catch{if(token===generation){output.replaceChildren();line('Bulletin unavailable. Check UTC selections and retained data.');}}
};
const off=providerClock.subscribe(s=>{root.querySelector('[data-clock]')!.textContent=s.validUtc&&Number.isFinite(Date.parse(s.validUtc))?'Map forecast reference '+s.validUtc+' · '+local(s.validUtc):'Map forecast reference unavailable.';});
root.querySelector<HTMLButtonElement>('[data-use]')!.onclick=()=>{const t=providerClock.state?.validUtc;time.value=t&&Number.isFinite(Date.parse(t))?t.slice(0,16):'';render();};
root.querySelector<HTMLButtonElement>('[data-back]')!.onclick=()=>context.openPanel('m4-api');host.append(root);render();return()=>{generation++;off();root.remove();};
}});}} satisfies Extension;
