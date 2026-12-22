import type {Extension} from '../api';
import {worldcover} from '../m4-terrain/worldcover';
export default {id:'m4-source-48',version:1,activate(context){return context.panel({
 id:'m4-source-48',title:'WorldCover land classes',group:'Site',mount(host){
 const root=document.createElement('section');
 root.style.cssText='line-height:1.6;overflow-wrap:anywhere';
 root.innerHTML='<h2>Land cover along a bearing</h2><p>ESA WorldCover 2021 v200 · nominal 10 m classes. Annual coverage is independent of the weather clock.</p><label>Land cover site<select data-site><option value="st-johns">St. John’s</option><option value="whitbourne">Whitbourne</option></select></label><label>Land cover bearing<input data-bearing type="range" min="0" max="360" value="0" step="1"></label><p data-selection></p><div data-evidence></div><p>Tree cover supplies no tree height or access permission. Masked and unclassified cells remain unknown. Category codes are never blended.</p><button data-back>Back to source catalogue</button>';
 root.querySelectorAll<HTMLElement>('select,input,button').forEach(e=>e.style.cssText='display:block;width:100%;min-height:44px;margin:8px 0;box-sizing:border-box');
 const site=root.querySelector<HTMLSelectElement>('[data-site]')!;
 const bearing=root.querySelector<HTMLInputElement>('[data-bearing]')!;
 site.value=context.getSelection().site==='whitbourne'?'whitbourne':'st-johns';
 const evidence=worldcover(root.querySelector<HTMLElement>('[data-evidence]')!,()=>context.basemap.getMap());
 const render=()=>{root.querySelector('[data-selection]')!.textContent='Direction '+bearing.value+'° clockwise from true north.';void evidence.update(site.value,Number(bearing.value),true);};
 const off=context.subscribe(s=>{if((s.site==='st-johns'||s.site==='whitbourne')&&site.value!==s.site){site.value=s.site;render();}});
 site.onchange=()=>{context.select({site:site.value});render();};bearing.oninput=render;
 root.querySelector<HTMLButtonElement>('[data-back]')!.onclick=()=>context.openPanel('m4-api');
 host.append(root);render();
 return()=>{off();evidence.destroy();root.remove();};
 }});}} satisfies Extension;
