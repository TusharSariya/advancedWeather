import type {Extension} from '../api';
export default {id:'m4-source-31',version:1,activate(context){
return context.panel({id:'m4-source-31',title:'Regional terrain',group:'Site',mount(host){
 const root=document.createElement('section');root.style.cssText='line-height:1.6;overflow-wrap:anywhere';
 root.innerHTML='<h2>MRDEM regional terrain</h2><p>NRCan MRDEM 30 m · static terrain context</p><label>Regional terrain site<select data-site><option value="st-johns">St. John’s</option><option value="whitbourne">Whitbourne</option></select></label><label>Terrain comparison<select data-mode><option>Regional elevation</option><option>Sector horizon</option><option>High-resolution transition</option></select></label><p data-status role="status"></p><p data-detail></p><button disabled>Show regional terrain layer</button><p>The documented product uses 30 m support and CGVD2013 orthometric metres. Local cell elevation, transform, footprint, source code, edition, acquisition age, receipt and uncertainty remain unknown.</p><p>Retain an eligible DTM and source-code subset with registration, mask, datum and receipt before enabling comparison. Voids and incompatible datums must withhold the affected result. Regional terrain cannot establish individual tree clearance.</p><button data-terrain>Open retained terrain coverage</button><button data-back>Back to source catalogue</button>';
 const site=root.querySelector<HTMLSelectElement>('[data-site]')!,mode=root.querySelector<HTMLSelectElement>('[data-mode]')!;
 for(const e of root.querySelectorAll<HTMLElement>('select,button')){e.classList.add('kit-control');e.style.cssText='display:block;min-height:44px;max-width:100%;margin-bottom:10px';}
 const render=()=>{
 root.querySelector('[data-status]')!.textContent='Unavailable at '+(site.value==='whitbourne'?'Whitbourne':'St. John’s')+'. No qualified MRDEM subset is retained.';
 root.querySelector('[data-detail]')!.textContent=[
 'A documented 30 m product specification supplies no local source-cell value. No elevation is displayed.',
 'Sector profile unavailable. A native subset with masks and qualified registration is required before tracing a horizon.',
 'Regional fallback remains unavailable. The separate terrain coverage view identifies retained NRCan centre evidence and coarse PVGIS profiles by their own sources.'
 ][mode.selectedIndex];
 };
 site.onchange=()=>{context.select({site:site.value});render();};mode.onchange=render;
 const off=context.subscribe(s=>{if(s.site==='st-johns'||s.site==='whitbourne')site.value=s.site;render();});
 root.querySelector<HTMLButtonElement>('[data-terrain]')!.onclick=()=>context.openPanel('m4-terrain');
 root.querySelector<HTMLButtonElement>('[data-back]')!.onclick=()=>context.openPanel('m4-api');
 host.append(root);render();return()=>{off();root.remove();};
}});}} satisfies Extension;
