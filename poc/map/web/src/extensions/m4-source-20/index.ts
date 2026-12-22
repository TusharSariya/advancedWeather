import type {Extension} from '../api';
export default {id:'m4-source-20',version:1,activate(context){
 return context.panel({id:'m4-source-20',title:'SIMBAD object search',group:'Sky',mount(host){
 const root=document.createElement('section');root.style.cssText='overflow-wrap:anywhere;line-height:1.6';
 const add=(tag:string,text:string)=>{const e=document.createElement(tag);e.textContent=text;root.append(e);return e;};
 add('h2','SIMBAD object search');add('p','Inspect readiness for a local name or alias lookup. No qualified SIMBAD objects are retained.');
 const label=add('label','Object name or alias');const input=document.createElement('input');input.type='search';input.maxLength=120;input.setAttribute('aria-label','Object name or alias');input.style.cssText='display:block;width:100%;box-sizing:border-box;min-height:44px';label.append(input);
 const button=add('button','Inspect local lookup') as HTMLButtonElement;button.className='kit-control';button.style.minHeight='44px';
 const result=add('p','Enter a target name to inspect the missing catalogue requirements.');result.setAttribute('role','status');
 button.onclick=()=>{const name=input.value.trim();result.textContent=name?`No qualified local result for “${name}”. Identity and aliases remain unverified. Retain a permitted catalogue record before resolving this name.`:'Enter a nonempty object name or alias.';};
 input.oninput=()=>{result.textContent='Search changed. Inspect the local lookup again.';};input.onkeydown=e=>{if(e.key==='Enter'){e.preventDefault();button.click();}};
 const select=add('button','Select catalogue target') as HTMLButtonElement;select.disabled=true;select.className='kit-control';
 add('p','Canonical ID, object type, coordinates, frame, epoch and band-specific magnitude are unavailable. Pointing and alias merging require validated metadata. Ambiguous matches must be selected explicitly.');
 add('h3','Evidence needed');add('p','Source readiness #469 must supply permitted immutable local catalogue records, alias identity, native units, frame and epoch, bibliography, receipt and edition. Proper motion is required before propagation. The existing interface research contains synthetic examples only.');
 const site=add('p','');const off=context.subscribe(s=>{site.textContent=`Selected site ${s.site==='whitbourne'?'Whitbourne':s.site==='st-johns'?'St. John’s':'unselected'}. Catalogue identity is independent of site. No target has been selected.`;});
 const back=add('button','Back to source catalogue') as HTMLButtonElement;back.className='kit-control';back.style.minHeight='44px';back.onclick=()=>context.openPanel('m4-api');host.append(root);
 return()=>{off();root.remove();};
 }});
}} satisfies Extension;
