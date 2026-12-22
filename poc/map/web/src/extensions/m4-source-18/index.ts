import type {Extension} from '../api';
import {providerClock,local} from '../m3-clock/model';
export default {id:'m4-source-18',version:1,activate(context){
 return context.panel({id:'m4-source-18',title:'Eclipse path and contacts',group:'Sky',mount(host){
 const root=document.createElement('section');root.style.cssText='overflow-wrap:anywhere;line-height:1.6';
 const add=(tag:string,text:string)=>{const e=document.createElement(tag);e.textContent=text;root.append(e);return e;};
 add('h2','Eclipse path and contacts');
 add('p','NASA catalogue and SVS reference inspector. Local archive review dated December 21, 2026 found no qualified native path or contact record.');
 const select=(name:string,values:string[])=>{const label=add('label',name);label.style.display='block';const s=document.createElement('select');s.setAttribute('aria-label',name);s.className='kit-control';s.style.cssText='display:block;min-height:44px;max-width:100%';values.forEach(v=>s.add(new Option(v,v)));label.append(s);return s;};
 const event=select('Eclipse reference',['April 2024 SVS archive','Other event']);
 const site=select('Eclipse site',['St. John’s','Whitbourne']);
 const phase=select('Contact type',['First contact','Second contact','Maximum','Third contact','Fourth contact']);
 const result=add('p','');result.setAttribute('role','status');
 const render=()=>{result.textContent=event.selectedIndex===0?
 'April 2024 reference · SVS 5123. '+site.value+' · '+phase.value+' unavailable. No verified site contact, path identifier or coverage classification is retained.':
 'Other event unavailable. Select the documented April 2024 reference to inspect its requirements.';};
 event.onchange=phase.onchange=render;site.onchange=()=>{context.select({site:site.selectedIndex===0?'st-johns':'whitbourne'});render();};
 const off=context.subscribe(s=>{site.selectedIndex=s.site==='whitbourne'?1:0;render();});
 const clock=add('p','');const offClock=providerClock.subscribe(s=>{clock.textContent=s.validUtc?'Map forecast '+s.validUtc+' · '+local(s.validUtc)+' America/St_Johns. Eclipse contacts use a separate event time.':'Map forecast time unavailable.';});
 const show=add('button','Show verified eclipse path') as HTMLButtonElement;show.disabled=true;show.className='kit-control';
 add('p','Contact UTC and local time, catalogue edition, native CRS, receipt, computation date, limb model, precision and uncertainty remain unknown. A greatest-eclipse time or central-line contact cannot supply a site contact. Path bounds do not establish limb-corrected timing.');
 add('h3','Evidence needed');
 add('p','Retain an eligible original archive with edition and receipt, validate native geometry and clock encoding, then obtain site-specific contacts with observer height and limb assumptions. Outside-path sites need their own circumstances. No interpolation or map footprint is inferred.');
 const link=add('a','NASA SVS archive reference') as HTMLAnchorElement;link.href='https://svs.gsfc.nasa.gov/5123/';link.target='_blank';link.rel='noopener noreferrer';
 const back=add('button','Back to source catalogue') as HTMLButtonElement;back.className='kit-control';back.style.cssText='display:block;min-height:44px;margin-top:12px';back.onclick=()=>context.openPanel('m4-api');
 host.append(root);render();return()=>{off();offClock();root.remove();};
 }});
}} satisfies Extension;
