import type { Extension } from '../api';
import { panel, textElement as el } from '../kit/primitives';
import evidence from '../../../../../../docs/experiments/m4/hrdps/capture-replay.json';

export default {id:'m4-hrdps',version:1,activate(context) {
 return context.panel({id:'m4-hrdps',title:'HRDPS weather layers',group:'Weather',mount(host) {
  const root=panel('HRDPS weather layers','Real retained forecast · Data Source: Environment and Climate Change Canada');
  const label=el('label','Weather field '), field=document.createElement('select');
  field.setAttribute('aria-label','HRDPS weather field');
  for(const [value,title] of [['TMP','Temperature · K'],['DPT','Dew point · K'],['RH','Relative humidity · %'],['WIND','Wind speed · m/s']]) field.add(new Option(title,value));
  label.append(field);
  const output=el('div',''); output.setAttribute('aria-live','polite'); root.append(label,output); host.append(root);
  function render() {
   output.replaceChildren();
   const selected=context.getSelection().validUTC;
   const frame=evidence.frames.find(f=>f.field===field.value && selected!==null && Date.parse(f.valid)===Date.parse(selected));
   output.append(el('p',`Linked forecast time: ${selected??'select an hour in Provider forecast'}`));
   if(!frame) {output.append(el('p','Unavailable at this hour. Retained new layers cover December 23 00:00–02:00 UTC only.'));return;}
   output.append(el('p',`${new Date(frame.valid).toLocaleString('en-CA',{timeZone:'America/St_Johns'})} America/St_Johns`));
   const unit=field.value==='WIND'?'m/s':frame.metadata.units;
   output.append(el('p',`Legend: ${field.selectedOptions[0].text}; native nearest grid cells. Values are forecasts, not success probabilities.`));
   const table=document.createElement('table');
   const caption=document.createElement('caption');caption.textContent='Public illustrative town comparison';table.append(caption);
   const header=document.createElement('tr');for(const s of ['Town','Value','Native cell'])header.append(el('th',s));table.append(header);
   for(const [name,p] of Object.entries(frame.points)) {const row=document.createElement('tr');row.append(el('th',name==='stjohns'?"St. John’s":'Whitbourne'),el('td',`${p.value.toFixed(3)} ${unit}`),el('td',`${p.index} (${p.lat.toFixed(5)}, ${p.lon.toFixed(5)})`));table.append(row);}
   output.append(table,el('p',`Initialization ${frame.initialization}; release unknown; complete source receipt ${frame.receipt}.`),el('p','This is a separately acquired retained replay. Its later receipt cannot inform the earlier M3 decision cutoff.'),el('p','Cloud sublevels unavailable. Precipitation quarantined because decoded units are unknown. Fog and visibility remain unqualified.'));
  }
  field.onchange=render;const stop=context.subscribe(render);render();return ()=>{stop();root.remove();};
 }});
}} satisfies Extension;
