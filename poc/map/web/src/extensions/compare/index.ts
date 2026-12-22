import type { Extension, ExtensionContext } from '../api';
import { panel, textElement as el } from '../kit/primitives';
import { sessionPins, examples } from '../pins/store';
import { localTime, utcForFrame } from '../profiles/model';
import { cloudAt, difference, loadComparison } from './model';
import './style.css';
export { loadComparison, cloudAt, difference } from './model';
export type { Comparison } from './model';
export function mountComparison(host: HTMLElement, context: ExtensionContext) {
  const root = panel('Compare sites', 'One shared map time, scenario and target. Cloud is simulated; Jupiter bearings are computed retained samples. Access and clearance remain unknown.');
  root.classList.add('compare-panel');
  const actions = el('div','', 'compare-actions');
  const button = (label: string, fn: () => void) => { const b = el('button',label); b.type='button'; b.onclick=fn; return b; };
  for (const pin of examples) actions.append(button(`Add ${pin.name}`, () => sessionPins.add(pin.coordinates)));
  actions.append(button('Reset comparison', () => {sessionPins.clear(); actions.querySelector('button')?.focus();}));
  const status=el('p',''); status.setAttribute('role','status');
  const output=el('div',''); root.append(actions,status,output); host.append(root);
  let controller: AbortController | undefined;
  let restoreFrame: string | null = null;
  const movedFocus = (event: FocusEvent) => {
    if (event.target !== document.body) restoreFrame = null;
  };
  document.addEventListener('focusin', movedFocus);
  function update() {
    const focused = document.activeElement;
    if (focused instanceof HTMLElement && output.contains(focused))
      restoreFrame = focused.closest<HTMLElement>('tr[data-frame]')?.dataset.frame ?? null;
    controller?.abort(); controller=new AbortController(); const signal=controller.signal;
    const selection=context.getSelection(), pins=sessionPins.snapshot().pins;
    output.replaceChildren();
    if (!pins.length) { status.textContent='Add sites to compare. No sites are ranked.'; return; }
    status.textContent='Loading synchronized evidence…';
    void loadComparison(selection,pins,signal).then(result => {
      if (signal.aborted) return;
      status.textContent=`${selection.validUTC ? localTime(selection.validUTC) : 'Unknown time'} · ${selection.validUTC ?? 'unknown UTC'} · scenario ${selection.scenario} · source ${selection.source} · target ${selection.target ?? 'jupiter'}. Release and actual availability unknown.`;
      const cards=el('div','','compare-cards');
      for (const {pin,details:d} of result.sites) {
        const card=el('section',''); card.dataset.site=pin.id;
        const frame=d?.profile?.frame ?? -1, cloud=cloudAt(d,frame), target=d?.target;
        card.append(el('h3',pin.name),el('p',`Cloud: ${cloud === null ? 'Unknown: no matching simulated reading' : `${cloud}% (simulated)`}`),el('p',target?.status==='ready' ? `${selection.target ?? 'jupiter'}: ${target.record.azimuthDeg.toFixed(1)}° bearing · ${target.record.altitudeDeg.toFixed(1)}° up (${target.record.evidence})` : `Target unknown: ${target?.reason ?? 'data unavailable'}`));
        const select=button(`Select ${pin.name}`,()=>sessionPins.select(pin.id)); select.setAttribute('aria-pressed',String(sessionPins.snapshot().active?.id===pin.id));
        card.append(select,button(`Remove ${pin.name}`,()=>{sessionPins.remove(pin.id); actions.querySelector('button')?.focus();})); cards.append(card);
      }
      const currentFrame = result.sites[0]?.details?.profile?.frame ?? -1;
      const currentDelta = difference(result.sites[0]?.details ?? null, result.sites[1]?.details ?? null, currentFrame);
      const summary = el('p', currentDelta === null ? 'Current difference unavailable: missing or unmatched evidence.' : `Current cloud difference: ${currentDelta} pp (${pins[0].name} minus ${pins[1].name}).`, 'compare-summary');
      output.append(summary, cards);
      const wrap=el('div','','compare-table'); wrap.tabIndex=0; wrap.setAttribute('role','region'); wrap.setAttribute('aria-label','Synchronized cloud time series');
      const table=el('table',''), head=el('thead',''), header=el('tr',''); table.append(el('caption','Simulated cloud cover (%) · same UTC window · first minus second (percentage points)'));
      for (const name of ['Local date / UTC',...pins.map(p=>p.name),'Difference']) {const th=el('th',name);th.scope='col';header.append(th);} head.append(header); table.append(head);
      const body=el('tbody','');
      for(let frame=0;frame<19;frame++) {
        const row=el('tr','');row.dataset.frame=String(frame); const utc=utcForFrame(frame); if(Date.parse(utc)===Date.parse(selection.validUTC ?? '')) row.setAttribute('aria-current','true');
        const th=el('th','');th.scope='row';th.append(button(`${localTime(utc)} / ${utc.slice(11,16)}Z`,()=>context.controls.clock.seek(frame)));row.append(th);
        result.sites.forEach(s=>{const v=cloudAt(s.details,frame);row.append(el('td',v===null?'Unknown: missing or unsupported':`${v}%`));});
        const delta=difference(result.sites[0]?.details ?? null,result.sites[1]?.details ?? null,frame);row.append(el('td',delta===null?'Unavailable: unmatched evidence':`${delta} pp`));body.append(row);
      }
      table.append(body);wrap.append(table);output.append(wrap);
      if (restoreFrame !== null && document.activeElement === document.body) {
        const frame = restoreFrame; restoreFrame = null;
        output.querySelector<HTMLButtonElement>(`tr[data-frame="${frame}"] button`)?.focus({preventScroll:true});
      }
    }).catch(()=>{if(!signal.aborted)status.textContent='Comparison unavailable: data request failed.';});
  }
  const stop=context.subscribe(update), stopPins=sessionPins.subscribe(update);
  return ()=>{controller?.abort();stop();stopPins();document.removeEventListener("focusin", movedFocus);root.remove();};
}
export default {id:'compare',version:1,activate(context){return context.panel({id:'compare',title:'Compare sites',group:'Sites',mount:host=>mountComparison(host,context)});}} satisfies Extension;
