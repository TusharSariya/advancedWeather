import type { Extension } from '../api';
import { panel, textElement as el } from '../kit/primitives';
import terrain from '../../../../../../docs/experiments/m3/horizon/result.json';
import lighting from '../../../../../../docs/experiments/m3/lighting/result.json';
import permission from '../../../../../../docs/experiments/m3/permission/synthetic.json';
import './style.css';

export default { id: 'm3-site-panel', version: 1, activate(context) {
 return context.panel({ id:'m3-site-panel', title:'Site evidence', group:'Site', mount(host) {
 const root=panel('Site evidence','Retained terrain · Synthetic lighting and permission · No verified observing access');
 root.classList.add('m3-site-panel');
 const controls=el('div',''), output=el('div',''); output.setAttribute('aria-live','polite');
 function choice(label:string, values:string[]) { const wrap=el('label',label), select=document.createElement('select'); select.setAttribute('aria-label',label); values.forEach(v=>select.add(new Option(v,v))); wrap.append(select); controls.append(wrap); return select; }
 const site=choice('Evidence location',['st-johns','whitbourne','displaced-pin']);
 const heading=choice('True heading',['5','180']);
 const fault=choice('Synthetic failure',['none','expired permission + missing terrain']);
 root.append(controls,output); host.append(root);
 function render() {
 const s=context.getSelection(); if(s.site) site.value=['st-johns','whitbourne'].includes(s.site)?s.site:'displaced-pin';
 output.replaceChildren();
 const local=s.validUTC?new Date(s.validUTC).toLocaleString('en-CA',{timeZone:'America/St_Johns'}):'Unavailable';
 output.append(el('p',`${local} America/St_Johns · active UTC ${s.validUTC??'unknown'} · source ${s.source}`));
 output.append(el('p',`Decision cutoff ${s.cutoff}. Evidence snapshots below retain their own dates; they are not a forecast for the active instant.`));
 const displaced=site.value==='displaced-pin', index=site.value==='whitbourne'?1:0;
 function card(title:string, summary:string, record:unknown) { const section=el('section',''); section.append(el('h3',title),el('p',summary)); const details=el('details',''); details.append(el('summary','Dated record or explicit gap')); const pre=el('pre',JSON.stringify(record,null,2)); details.append(pre); section.append(details); output.append(section); }
 card('Grid & terrain',displaced?'Unsupported displaced pin: no inherited terrain or grid evidence.':'Retained exact town anchor. Grid-centre offset unknown; query distance is not pixel-centre distance. Actual angular clearance unknown.',displaced?{gap:'No retained matching point',checked:'2026-12-22'}:terrain.sites[index].site_evidence);
 card('Local obstructions','Trees and buildings unresolved. Surface minus ground is not an angular obstruction.',{gap:'No dated local obstruction survey',checked:'2026-12-22'});
 const light=lighting[index*2+(heading.value==='180'?1:0)];
 card('Directional lighting',displaced?'Unknown at displaced pin.':`Synthetic snapshot at ${light.target_local}: regional proxy ${light.regional_value} ${light.regional_unit}; lamp sector membership ${light.lamp_sector_exposure}; target masked ${light.target_masked??'unknown'}. Actual glare unknown.`,displaced?{gap:'No local lighting evidence',checked:'2026-12-22'}:light);
 card('Permission interval','Town anchors have no verified permission. The separate synthetic full-visit example cannot authorize either town or the displaced pin.',permission);
 if(fault.value!=='none') { output.append(el('p','Synthetic clear sky does not establish usability. Permission expired: hold. Terrain sector missing: clearance unknown.')); }
 output.append(el('p','Camera, visual and telescope outcomes remain unverified. No percentage success or safety claim.'));
 }
 site.onchange=()=>context.select({site:site.value}); heading.onchange=fault.onchange=render;
 const stop=context.subscribe(render);
 return ()=>{stop();root.remove();};
 }});
}} satisfies Extension;
