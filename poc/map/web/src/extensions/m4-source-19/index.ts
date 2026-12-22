import type {Extension} from '../api';
import {providerClock,local} from '../m3-clock/model';
export default {id:'m4-source-19',version:1,activate(context){
return context.panel({id:'m4-source-19',title:'Eclipse uncertainty',group:'Sky',mount(host){
 const root=document.createElement('section');root.style.cssText='line-height:1.6;overflow-wrap:anywhere';
 const add=(tag:string,text:string)=>{const e=document.createElement(tag);e.textContent=text;root.append(e);return e;};
 add('h2','Eclipse shadow uncertainty');
 add('p','Reference context from the retained NASA source review dated December 21, 2026. No local contact times or measured shadow footprint are retained.');
 const label=add('label','Inspect an assumption ');
 const choice=document.createElement('select');choice.setAttribute('aria-label','Shadow assumption');choice.className='kit-control';choice.style.cssText='min-height:44px;max-width:100%';
 for(const name of ['Path edge','Observer elevation','Lunar limb'])choice.add(new Option(name,name));label.append(choice);
 const explanation=add('p','');explanation.setAttribute('role','status');
 const details:Record<string,string>={
 'Path edge':'Path-edge example is conceptual. Without a verified timed footprint, coordinate reference system, observer height and limb model, distance to the edge and contact precision are unknown.',
 'Observer elevation':'Observer elevation and its vertical reference are required for local geometry. No qualified observer-height correction is available for either illustrative town.',
 'Lunar limb':'Lunar topography can affect contact timing. A limb model and contact type are required independently. A centreline alone cannot establish a limb contact.'
 };
 const render=()=>{explanation.textContent=details[choice.value]||'Reference unavailable. Precise edge claims remain withheld.';};choice.onchange=render;render();
 add('p','Local contacts, edge distance, uncertainty in seconds and geographic coverage remain unavailable. Reference material leaves any selected event time unchanged.');
 const site=add('p',''),clock=add('p','');
 const off=context.subscribe(s=>{site.textContent='Selected site '+(s.site==='whitbourne'?'Whitbourne':s.site==='st-johns'?'St. John’s':'not selected')+'. Local geometry remains unverified.';});
 const offClock=providerClock.subscribe(s=>{clock.textContent=s.validUtc?'Map forecast reference '+s.validUtc+' · '+local(s.validUtc)+' America/St_Johns. This is separate from an eclipse contact.':'Map forecast reference unavailable.';});
 add('h3','Retained reference');
 const link=add('a','NASA shadow geometry explanation') as HTMLAnchorElement;link.href='https://svs.gsfc.nasa.gov/5366/';link.target='_blank';link.rel='noopener noreferrer';link.style.cssText='display:block;min-height:44px;color:#a9dfeb';
 add('p','Educational visualization, no numeric contact API verified. The external reference is optional. If unavailable, precise geometry stays unknown. Publication, local receipt and edition of a numeric geometry product are unavailable.');
 const back=add('button','Back to source catalogue') as HTMLButtonElement;back.className='kit-control';back.style.minHeight='44px';back.onclick=()=>context.openPanel('m4-api');
 host.append(root);return()=>{off();offClock();root.remove();};
}});
}} satisfies Extension;
