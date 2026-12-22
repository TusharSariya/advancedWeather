export function guidancePanel(host: HTMLElement) {
 const box=document.createElement('section');box.className='aurora-source';
 box.innerHTML='<h2>NOAA space weather guidance</h2><p>Retained planetary guidance and upstream measurements. Local aurora visibility is unknown.</p><label>Decision cutoff UTC<input data-cutoff value="2026-12-22T17:28:00Z"></label><label>Guidance target UTC<input data-target value="2026-12-22T18:00:00Z"></label><button>Inspect retained guidance</button><div aria-live="polite"></div>';
 host.append(box);let generation=0;
 const output=box.querySelector('div')!;
 const line=(parent:HTMLElement,text:string)=>{const p=document.createElement('p');p.textContent=text;parent.append(p);};
 const local=(s:string)=>new Date(s).toLocaleString('en-CA',{timeZone:'America/St_Johns'})+' NST';
 const show=(v:unknown)=>v===null||v===undefined?'Missing':String(v);
 async function read(){
  const token=++generation;output.replaceChildren();
  const q=new URLSearchParams({cutoff:box.querySelector<HTMLInputElement>('[data-cutoff]')!.value,target:box.querySelector<HTMLInputElement>('[data-target]')!.value});
  try{
   const r=await fetch('/api/extensions/v1/m4_aurora/guidance?'+q);const data=await r.json();if(token!==generation)return;if(!r.ok)throw Error();
   for(const [name,p] of Object.entries(data.products) as [string,any][]){
    const detail=document.createElement('details'),summary=document.createElement('summary');summary.textContent=name+' · '+p.status;detail.append(summary);
    line(detail,p.reason);if(p.receipt)line(detail,'Received '+local(p.receipt)+' · SHA256 '+p.digest);
    if(p.issued)line(detail,'Issued '+local(p.issued));
    if(p.bins){
     line(detail,p.selected?(name==='outlook'?'Target daily largest Kp ':'Target three-hour Kp ')+p.selected.kp:'Target outside retained guidance');
     const table=document.createElement('table');const caption=document.createElement('caption');caption.textContent=name==='outlook'?'Daily outlook · flux sfu, A index and largest daily Kp':'Three-hour planetary Kp';table.append(caption);
     for(const b of p.bins){const tr=document.createElement('tr');for(const v of [local(b.start),local(b.end),b.kp,b.scale||'',...(name==='outlook'?[b.radioFlux,b.aIndex]:[])]){const td=document.createElement('td');td.textContent=show(v);tr.append(td);}table.append(tr);}detail.append(table);
    } else line(detail,'Active samples '+show(p.sampleCount)+' · duplicate instants excluded '+show(p.duplicateKeysExcluded));
    output.append(detail);
   }
   line(output,'Paired active source measurements '+data.pairs.length+' shown of '+show(data.pairCount)+' · unmatched '+show(data.unpairedCount));
   if(data.pairs.length){
    const select=document.createElement('select');select.setAttribute('aria-label','Measurement UTC');
    data.pairs.forEach((p:any,i:number)=>{const o=document.createElement('option');o.value=String(i);o.textContent=local(p.utc)+' · '+p.source;select.append(o);});
    const values=document.createElement('div');output.append(select,values);
    const render=()=>{const p=data.pairs[Number(select.value)];values.replaceChildren();line(values,'Age at target '+p.mag.ageMinutes.toFixed(1)+' minutes');line(values,'Bt '+show(p.mag.values.bt)+' nT · Bz GSM '+show(p.mag.values.bz_gsm)+' nT');line(values,'Speed '+show(p.wind.values.proton_speed)+' km/s · Density '+show(p.wind.values.proton_density)+' cm⁻³ · Temperature '+show(p.wind.values.proton_temperature)+' K');line(values,'Native magnetic flags '+JSON.stringify(p.mag.flags));line(values,'Native wind flags '+JSON.stringify(p.wind.flags));};select.onchange=render;render();
   }
  }catch{if(token===generation)line(output,'Guidance unavailable. Check UTC selection and local cache.');}
 }
 box.querySelector('button')!.onclick=()=>void read();
 box.querySelectorAll('input').forEach(i=>i.oninput=()=>{generation++;output.replaceChildren();});
 return ()=>{generation++;box.remove();};
}
