import type { Extension } from '../api';
import { textElement as el } from '../kit/primitives';
import { scans, cutoff, selectScan, local } from './model';
import './style.css';
export default {id:'m3-satellite',version:1,activate(context){
 return context.panel({id:'m3-satellite',title:'Satellite laboratory',group:'Weather',mount(host){
 const root=el('section',''); root.className='m3-satellite';
 root.append(el('p','LOCAL SIMULATION · SATELLITE'),el('h2','One sky, two clocks'),el('p','Synthetic scan schematic and synthetic forecast only. No real imagery or measured forecast skill. Provider forecast and explorer clocks remain unchanged.'));
 const toggle=el('input','');toggle.type='checkbox';toggle.checked=true;
 const label=el('label','Show observation');label.prepend(toggle);
 const scenario=el('select','');scenario.setAttribute('aria-label','Evidence scenario');
 for(const [value,text] of [['earlier','22:00 · earlier scan'],['delayed','22:03 · delayed scan received'],['gap','22:00 · eligible scan removed'],['expired','22:21 · observation expired']]) {const o=el('option',text);o.value=value;scenario.append(o);}
 const forecast=el('select','');forecast.setAttribute('aria-label','Synthetic forecast validity');
 for(const t of ['2026-12-23T02:30:00Z','2026-12-23T03:30:00Z']){const o=el('option',local(t));o.value=t;forecast.append(o);}
 const summary=el('div','');summary.setAttribute('role','status');
 const graphic=el('div','');graphic.className='sat-schematic';graphic.setAttribute('aria-label','Synthetic observation schematic');
 root.append(label,el('label','Decision cutoff scenario'),scenario,el('label','Synthetic forecast valid time'),forecast,summary,graphic);
 function render(){
 const time=scenario.value==='delayed'?'2026-12-23T01:33:00Z':scenario.value==='expired'?'2026-12-23T01:51:00Z':cutoff;
 const result=selectScan(time,scenario.value==='gap'?scans.filter(s=>s.id!=='earlier'):scans);
 summary.replaceChildren(el('p','Decision cutoff: '+local(time)),el('p','Synthetic forecast run: '+local('2026-12-23T00:30:00Z')),el('p','Forecast validity: '+local(forecast.value)));
 graphic.replaceChildren();
 if(!toggle.checked){summary.append(el('p','Observation off. Original synthetic forecast run and selected validity preserved.'));graphic.append(el('span','SYNTHETIC FORECAST · '+(forecast.selectedIndex? '70':'40')+'% total cloud'));return;}
 if(!result.scan){summary.append(el('p',result.reason+'. Old observation pixels cleared.'),el('p','Overhead unavailable. Direction unavailable: no eligible observation. Motion unavailable: scan gap.'));return;}
 const s=result.scan;
 summary.append(el('p','Scan '+s.id+' · acquisition '+local(s.start)+' – '+local(s.end)),el('p','Complete receipt: '+local(s.receipt)+' · age at cutoff: '+result.age+' minutes'),el('p','Channel: synthetic infrared · Quality: fixture good · Issue/release: unknown'),el('p','Overhead: illustrative cloudy cell at both town anchors. Direction at 10° elevation: unavailable; cloud height and geographic registration unverified.'),el('p','Motion unavailable: this schematic contains no registered image pair. A delayed scan cannot affect an earlier cutoff.'));
 graphic.append(el('span','SYNTHETIC SCHEMATIC · '+s.id),el('p','St. John’s 47.56, −52.71 · Whitbourne 47.42, −53.55'));
 }
 toggle.onchange=render;scenario.onchange=render;forecast.onchange=render;host.append(root);render();return()=>root.remove();
 }});
}} satisfies Extension;
