import type {Extension} from '../api';
import {providerClock,local} from '../m3-clock/model';
export default {id:'m4-source-21',version:1,activate(context){
return context.panel({id:'m4-source-21',title:'Meteor shower calendar',group:'Sky',mount(host){
const root=document.createElement('section');root.style.cssText='overflow-wrap:anywhere;line-height:1.6';
const add=(tag:string,text:string)=>{const e=document.createElement(tag);e.textContent=text;root.append(e);return e;};
add('h2','Meteor shower calendar');
add('p','International Meteor Organization • edition review dated 2026-12-21. No qualified shower extract is retained.');
const label=add('label','Requested calendar edition');const edition=document.createElement('select');edition.setAttribute('aria-label','Requested calendar edition');edition.className='kit-control';edition.style.minHeight='44px';
for(const year of ['2027','2026','2028'])edition.add(new Option(year,year));label.append(edition);
const status=add('p','');status.setAttribute('role','status');
const render=()=>{status.textContent=edition.value==='2027'?'The 2027 publication was identified in the retained review. Its activity intervals, peak and radiant have not been qualified locally.':'This edition has no qualified local publication or shower records. Event timing is unavailable.';};
edition.onchange=render;render();
const clock=add('p','');const site=add('p','');
const offClock=providerClock.subscribe(s=>{clock.textContent=s.validUtc&&Number.isFinite(Date.parse(s.validUtc))?'Selected forecast instant '+s.validUtc+' • '+local(s.validUtc)+' America/St_Johns. Calendar event timing remains unavailable.':'Select a valid forecast hour to inspect its UTC and local date.';});
const offSite=context.subscribe(s=>{site.textContent='Selected site '+(s.site==='whitbourne'?'Whitbourne':s.site==='st-johns'?'St. John’s':'not selected')+'. Local darkness and radiant altitude are unavailable for this calendar.';});
const list=document.createElement('dl');for(const key of ['Shower and activity interval','Peak time and uncertainty','Radiant coordinates, epoch and drift','Publication, receipt and revision','Local darkness and radiant altitude']){const dt=document.createElement('dt'),dd=document.createElement('dd');dt.textContent=key;dd.textContent='Unknown';list.append(dt,dd);}root.append(list);
add('p','An original UT maximum requires a documented conversion before UTC or local dates can be shown. Missing radiant metadata suppresses derived altitude. Published zenithal hourly rate describes ideal conditions and cannot supply your expected meteor count.');
const show=add('button','Show shower window') as HTMLButtonElement;show.disabled=true;show.className='kit-control';
add('h3','Evidence needed');add('p','A reviewed edition with source page, original activity and maximum text, time convention, radiant epoch and drift, receipt, correction history and retention permission. No shower dates or rates are inferred from the synthetic reader fixture.');
const back=add('button','Back to source catalogue') as HTMLButtonElement;back.className='kit-control';back.style.minHeight='44px';back.onclick=()=>context.openPanel('m4-api');host.append(root);
return()=>{offClock();offSite();root.remove();};
}});
}} satisfies Extension;
