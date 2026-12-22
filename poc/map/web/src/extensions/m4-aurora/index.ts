import type { Extension } from '../api';
export default {
  id:'m4-aurora', version:1,
  activate(context) {
    return context.panel({id:'m4-aurora',title:'Aurora evidence',group:'Evidence',mount(host) {
      const root=document.createElement('section');
      root.innerHTML='<h2>Aurora at setup</h2><p>Illustrative St. John’s (47.56, −52.71) and Whitbourne (47.42, −53.55). Regional evidence cannot establish local visibility.</p><label>Method <select><option>visual</option><option>camera</option><option>telescope</option></select></label><label>Readiness UTC <input aria-label="Readiness UTC" value="2026-12-22T15:10:00Z"></label><button>Read local evidence</button><button data-retained>Load retained real sample</button><p aria-live="polite"></p><div></div>';
      host.append(root); let generation=0;
      const status=root.querySelector('p[aria-live]')!, rows=root.querySelector('div')!;
      async function read(retained=false) {
        const token=++generation; rows.replaceChildren(); status.textContent='Reading local evidence…';
        const selection=context.getSelection();
        const q=new URLSearchParams({target:retained ? '2026-12-22T16:25:00Z' : selection.validUTC || '2026-12-23T01:30:00Z',setup:root.querySelector('input')!.value,cutoff:retained ? '2026-12-22T15:10:00Z' : selection.cutoff,method:root.querySelector('select')!.value});
        try {
          const response=await fetch('/api/extensions/v1/m4_aurora/evidence?'+q); const data=await response.json();
          if(token!==generation)return;
          if(!response.ok || !Array.isArray(data.rows))throw Error();
          status.textContent=data.outcome+' · '+data.method+' · '+new Date(data.setup).toLocaleString('en-CA',{timeZone:'America/St_Johns'})+' America/St_Johns';
          for(const row of data.rows) {const detail=document.createElement('details'),summary=document.createElement('summary'),p=document.createElement('p');summary.textContent=`Row ${row.row} · ${row.name} · ${row.status}`;p.textContent=JSON.stringify(row);detail.append(summary,p);rows.append(detail);}
        } catch {if(token===generation)status.textContent='Evidence unavailable. Repair local input and retry. No provider fetch was attempted.';}
      }
      root.querySelector('button')!.onclick=()=>void read(); root.querySelector('select')!.onchange=()=>void read();
      root.querySelector<HTMLButtonElement>('[data-retained]')!.onclick=()=>void read(true);
      void read(true);
      const off=context.subscribe(()=>{generation++;rows.replaceChildren();status.textContent='Selection changed. Read local evidence to update.';});
      status.textContent='Local evidence only. Read to inspect source availability. Camera, visual and telescope outcomes remain distinct and unknown.';
      return ()=>{generation++;off();root.remove();};
    }});
  }
} satisfies Extension;
