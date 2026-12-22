import type { Extension } from '../api';
import { replayMode } from '../replay/mode';
import { loadReplay } from '../replay/trace';
import { timelineState } from './state';
import { local, START, instant, type Inputs } from './model';
import './style.css';
export default { id:'timeline',version:1,activate(context) {
  const state=timelineState(context.app), mode=replayMode(context);
  return context.panel({id:'timeline',title:'Trip timeline',group:'Trip',mount(host) {
    const root=document.createElement('section'); root.className='trip-timeline';
    root.innerHTML='<h2>Trip timeline sandbox</h2><p>Simulated inputs · computed feasibility, not observations. America/St_Johns. UTC dates required. Observing opportunity is not a claim of clear sky.</p><p role="status">Loading retained baseline…</p><form aria-label="Trip sandbox"><fieldset disabled><legend>Departure and return constraints</legend></fieldset></form><div class="timeline-results"></div>';
    host.append(root);
    const status=root.querySelector('p[role]')!, form=root.querySelector('form')!, fields=root.querySelector('fieldset')!, results=root.querySelector('.timeline-results')!;
    const controls={} as Record<keyof Inputs,HTMLInputElement>;
    for(const [key,label] of Object.entries({departure:'Leave now (UTC)',laterDeparture:'Leave later (UTC)',setup:'Setup minutes at both sites',delay:'Outbound delay minutes',deadline:'Return deadline (UTC)'})) {
      const l=document.createElement('label'), i=document.createElement('input'); i.name=key; i.id='trip-'+key; l.htmlFor=i.id; l.textContent=label; i.required=true;
      i.type=['setup','delay'].includes(key)?'number':'text'; if(i.type==='number'){i.min='0';i.max='1440';i.step='any';} controls[key as keyof Inputs]=i; fields.append(l,i);
    }
    const apply=document.createElement('button'); apply.textContent='Apply sandbox'; apply.type='submit';
    const reset=document.createElement('button'); reset.textContent='Restore frozen baseline'; reset.type='button'; fields.append(apply,reset);
    function render() {
      for(const key of Object.keys(controls) as (keyof Inputs)[]) controls[key].value=String(state.inputs[key]);
      results.replaceChildren(); if(!mode.active) { status.textContent='Enter trip mode to view the sandbox.'; results.textContent='Timeline unavailable outside trip mode.'; return; }
      status.textContent='Simulated sandbox · clear interval Jan 9 22:00–22:20 · continuous goal 10 minutes';
      const axis=document.createElement('p'); axis.textContent=`Shared axis: ${local(START)} → ${local(state.inputs.deadline)}`; results.append(axis);
      for(const option of state.options) {
        const heading=document.createElement('h3'); heading.textContent=`${option.id}: ready ${local(option.ready)}`; results.append(heading);
        const bar=document.createElement('div'); bar.className='phase-axis'; bar.setAttribute('aria-hidden','true');
        const span=instant(state.inputs.deadline)-instant(START);
        for(const phase of option.phases) { const block=document.createElement('span'); block.title=phase.name; block.style.left=`${Math.max(0,(instant(phase.start)-instant(START))/span*100)}%`; block.style.width=`${Math.max(0,(instant(phase.end)-instant(phase.start))/span*100)}%`; bar.append(block); } results.append(bar);
        const detail=document.createElement('p'); detail.textContent=`Latest observing end ${local(option.latestEnd)}. ${option.usableMinutes} usable minutes; longest continuous ${option.continuousMinutes}. ${option.reasons.join(' ')}`; results.append(detail);
        const list=document.createElement('ul'); for(const phase of option.phases){ const li=document.createElement('li');li.textContent=`${phase.name}: ${local(phase.start)}–${local(phase.end)}`;list.append(li); } results.append(list);
      }
    }
    form.onsubmit=e=>{e.preventDefault();try { state.set({departure:controls.departure.value,laterDeparture:controls.laterDeparture.value,setup:Number(controls.setup.value),delay:Number(controls.delay.value),deadline:controls.deadline.value}); } catch(error){results.replaceChildren(); status.textContent=String(error);}};
    reset.onclick=()=>state.reset();
    const unsubscribe=state.subscribe(render), detach=mode.subscribe(render), abort=new AbortController();
    void loadReplay(abort.signal).then(()=>{if(!abort.signal.aborted){fields.disabled=false; mode.enter();render();}}).catch(()=>{if(!abort.signal.aborted){results.replaceChildren();status.textContent='Retained baseline unavailable. Timeline disabled.';}});
    return ()=>{abort.abort();unsubscribe();detach();root.remove();};
  }});
}} satisfies Extension;
