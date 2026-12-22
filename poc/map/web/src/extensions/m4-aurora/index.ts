import type { Extension } from '../api';
export default {
  id:'m4-aurora', version:1,
  activate(context) {
    return context.panel({id:'m4-aurora',title:'Aurora evidence',group:'Evidence',mount(host) {
      const root=document.createElement('section');
      root.innerHTML='<h2>Aurora at setup</h2><p>Illustrative St. John’s (47.56, −52.71) and Whitbourne (47.42, −53.55). Regional evidence cannot establish local visibility.</p><label>Method <select><option>visual</option><option>camera</option><option>telescope</option></select></label><label>Readiness UTC <input aria-label="Readiness UTC" value="2026-12-22T15:10:00Z"></label><button>Read local evidence</button><button data-retained>Load retained real sample</button><p aria-live="polite"></p><div></div>';
      host.append(root); let generation=0, retainedSelection=true;
      root.style.cssText="overflow-wrap:anywhere;max-width:100%;";
      const local=(value:string)=>new Date(value).toLocaleString('en-CA',{timeZone:'America/St_Johns'})+' America/St_Johns';
      const status=root.querySelector('p[aria-live]')!, rows=root.querySelector('div')!;
      async function read(retained=retainedSelection) {
        retainedSelection=retained;
        const token=++generation; rows.replaceChildren(); status.textContent='Reading local evidence…';
        const selection=context.getSelection();
        const q=new URLSearchParams({target:retained ? '2026-12-22T16:25:00Z' : selection.validUTC || '2026-12-23T01:30:00Z',setup:root.querySelector('input')!.value,cutoff:retained ? '2026-12-22T15:10:00Z' : selection.cutoff,method:root.querySelector('select')!.value});
        try {
          const response=await fetch('/api/extensions/v1/m4_aurora/evidence?'+q); const data=await response.json();
          if(token!==generation)return;
          if(!response.ok || !Array.isArray(data.rows))throw Error();
          status.textContent=data.outcome+' · '+data.method+' · '+new Date(data.setup).toLocaleString('en-CA',{timeZone:'America/St_Johns'})+' America/St_Johns';
          for(const row of data.rows) {
            const detail=document.createElement('details'),summary=document.createElement('summary');
            summary.textContent=`Row ${row.row} · ${row.name} · ${row.status}`;
            detail.append(summary);
            const line=(label:string,value:unknown)=>{const p=document.createElement('p');p.textContent=label+': '+String(value);detail.append(p);};
            line('Role',row.role ?? 'Supporting evidence');line('Availability',row.reason);
            if(row.anchors){
              detail.open=true;
              line('Source','NOAA / NWS Space Weather Prediction Center · OVATION');
              line('Interpretation','Native model intensity, 0–100. Not calibrated local visibility or observing success probability. Driver method unknown.');
              for(const [label,key] of [['Observation','observationUtc'],['Forecast','valid'],['Original receipt','originalReceipt'],['Indexed receipt','receipt']] as const) if(row[key])line(label,local(row[key]));
              line('Setup',local(data.setup));line('Observation age at setup',row.observationAgeMinutes+' minutes');
              line('Provider release',row.release ? local(row.release) : 'Unknown');
              const table=document.createElement('table');table.style.width='100%';
              const caption=document.createElement('caption');caption.textContent='Nearest native grid points';table.append(caption);
              const tr=document.createElement('tr');for(const name of ['Town','Grid lon / lat','Intensity']){const th=document.createElement('th');th.textContent=name;tr.append(th);}table.append(tr);
              for(const a of row.anchors){const tr=document.createElement('tr');for(const value of [a.site,`${a.longitude}° / ${a.latitude}°`,a.nativeIntensity]){const td=document.createElement('td');td.textContent=String(value);tr.append(td);}table.append(tr);}detail.append(table);
            }
            rows.append(detail);
          }
        } catch {if(token===generation)status.textContent='Evidence unavailable. Repair local input and retry. No provider fetch was attempted.';}
      }
      root.querySelector('button')!.onclick=()=>void read(false); root.querySelector('select')!.onchange=()=>void read();
      root.querySelector<HTMLButtonElement>('[data-retained]')!.onclick=()=>void read(true);
      const off=context.subscribe(()=>{if(!retainedSelection){generation++;rows.replaceChildren();status.textContent='Selection changed. Read local evidence to update.';}});
      status.textContent='Local evidence only. Read to inspect source availability. Camera, visual and telescope outcomes remain distinct and unknown.';
      void read(true);
      return ()=>{generation++;off();root.remove();};
    }});
  }
} satisfies Extension;
