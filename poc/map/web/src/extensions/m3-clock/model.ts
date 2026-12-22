export interface Provenance { packageId: string; run: string; source: string; synthetic: boolean; issueUtc: string | null; releaseUtc: string | null; fullReceiptUtc: string; revision: string; validUtc?: string; cutoffUtc?: string }
export interface Area { generation: number; provenance: Provenance; cells: {index:number;lat:number;lon:number;corners:number[][];value:number|null}[]; sites: Record<string,number>; coverage: {status:string} }
export interface ProviderState { packageId:string; generation:number; run:string; validUtc:string; cutoffUtc:string; receipt:string; issueUtc:string|null; releaseUtc:string|null; loading:boolean; error:string|null; area:Area|null }
interface Package { provenance:Provenance; coverage:{nativeTimes:string[]} }
const base='/api/extensions/v1/m3_packages';
export function local(utc:string) { return new Intl.DateTimeFormat('en-CA',{timeZone:'America/St_Johns',year:'numeric',month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit',hourCycle:'h23',timeZoneName:'short'}).format(new Date(utc)); }
export function createClock(fetcher:typeof fetch=fetch) {
 let packages:Package[]=[], times:string[]=[], state:ProviderState|null=null, timer:ReturnType<typeof setInterval>|undefined;
 const listeners=new Set<(s:ProviderState)=>void>();
 const emit=()=>{if(state) listeners.forEach(fn=>fn({...state!}));};
 async function select(index:number) {
  if(!state || !times[index]) return;
  const generation=state.generation+1;
  state={...state,generation,validUtc:times[index],loading:true,error:null,area:null}; emit();
  const expected={...state};
  try {
   const q=new URLSearchParams({run:expected.run,validUtc:expected.validUtc,cutoffUtc:expected.cutoffUtc,generation:String(generation),west:'-54.5',east:'-52',south:'46.5',north:'48.5'});
   const response=await fetcher(`${base}/${encodeURIComponent(expected.packageId)}/area?${q}`);
   if(!response.ok) throw Error('Frame unavailable');
   const area:Area=await response.json();
   if(state.generation!==generation) return;
   if(area.generation!==generation || area.provenance.packageId!==expected.packageId || area.provenance.run!==expected.run || area.provenance.validUtc!==expected.validUtc || area.provenance.cutoffUtc!==expected.cutoffUtc) throw Error('Response identity mismatch');
   state={...state,loading:false,area}; emit();
  } catch(e) { if(state.generation===generation) {state={...state,loading:false,error:String(e),area:null};emit();} }
 }
 function pause(){clearInterval(timer);timer=undefined;}
 function choose(id:string){pause();const p=packages.find(p=>p.provenance.packageId===id);if(!p)return;const m=p.provenance;times=[...new Set(p.coverage.nativeTimes)].sort();state={packageId:id,generation:(state?.generation??0)+1,run:m.run,validUtc:times[0]??'',cutoffUtc:m.fullReceiptUtc,receipt:m.fullReceiptUtc,issueUtc:m.issueUtc,releaseUtc:m.releaseUtc,loading:false,error:times.length?null:'No native times',area:null};emit();void select(0);}
 return {get state(){return state;},get times(){return times;},get packages(){return packages;},select,choose,pause,
 subscribe(fn:(s:ProviderState)=>void){listeners.add(fn);if(state)fn({...state});return()=>{listeners.delete(fn);};},
 async init(){if(packages.length)return;const r=await fetcher(`${base}/catalogue`);if(!r.ok)throw Error('Catalogue unavailable');packages=(await r.json()).packages;packages.sort((a,b)=>Number(b.provenance.source==='HRDPS'&&!b.provenance.synthetic)-Number(a.provenance.source==='HRDPS'&&!a.provenance.synthetic)||Date.parse(b.provenance.run)-Date.parse(a.provenance.run));if(!packages.length)throw Error('No retained packages');choose(packages[0].provenance.packageId);},
 play(){pause();timer=setInterval(()=>{const i=times.indexOf(state?.validUtc??'');if(i>=times.length-1){pause();return;}void select(i+1);if(i+1===times.length-1)pause();},1000);}
 };
}
export const providerClock=createClock();
export const subscribeProvider=providerClock.subscribe;
export function mountClock(host:HTMLElement,onFrame:(state:ProviderState)=>void):()=>void {
 const view=document.createElement('section');view.setAttribute('aria-label','Provider time');view.style.cssText='max-width:100%;overflow-wrap:anywhere';
 const packageSelect=document.createElement('select');packageSelect.setAttribute('aria-label','Forecast package');packageSelect.style.maxWidth='100%';
 const slider=document.createElement('input');slider.type='range';slider.min='0';slider.step='1';slider.setAttribute('aria-label','Provider valid time');slider.style.width='100%';
 const ticks=document.createElement('p'),status=document.createElement('p');status.setAttribute('role','status');
 const play=document.createElement('button');play.textContent='Play';play.onclick=()=>providerClock.play();
 const pause=document.createElement('button');pause.textContent='Pause';pause.onclick=()=>providerClock.pause();
 packageSelect.onchange=()=>providerClock.choose(packageSelect.value);slider.oninput=()=>{providerClock.pause();void providerClock.select(Number(slider.value));};
 view.append(packageSelect,slider,play,pause,ticks,status);host.append(view);
 let disposed=false;
 const off=providerClock.subscribe(s=>{
  packageSelect.replaceChildren(...providerClock.packages.map(p=>{const o=document.createElement('option');o.value=p.provenance.packageId;o.textContent=`${p.provenance.synthetic?'Synthetic':'Retained'} ${p.provenance.source} ${p.provenance.run}`;return o;}));packageSelect.value=s.packageId;
  slider.max=String(Math.max(0,providerClock.times.length-1));slider.value=String(providerClock.times.indexOf(s.validUtc));slider.setAttribute('aria-valuetext',`${local(s.validUtc)} (${s.validUtc})`);
  ticks.textContent=providerClock.times.map((t,i)=>`${i&&Date.parse(t)-Date.parse(providerClock.times[i-1])>3600000?'[Gap: unavailable lead] ':''}${local(t)} (${t})`).join(' · ');
  status.textContent=`Valid ${local(s.validUtc)} (${s.validUtc}). Run ${s.run}; issue ${s.issueUtc??'unknown'}; release ${s.releaseUtc??'unknown'}; complete receipt ${s.receipt}; cutoff ${s.cutoffUtc}; age since run ${(Math.max(0,Date.now()-Date.parse(s.run))/3600000).toFixed(1)} hours. ${s.loading?'Loading; previous pixels cleared.':s.error??''}`;onFrame(s);
 });
 void providerClock.init().catch(e=>{if(!disposed)status.textContent=String(e);});
 return()=>{disposed=true;providerClock.pause();off();view.remove();};
}
