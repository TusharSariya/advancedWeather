import type {Extension} from '../api';
import {providerClock,local} from '../m3-clock/model';
export default {id:'m4-source-10',version:1,activate(context){
 return context.panel({id:'m4-source-10',title:'CAMS column aerosols',mount(host){
 const root=document.createElement('section');root.style.cssText='overflow-wrap:anywhere;line-height:1.6';
 const add=(tag:string,text:string)=>{const e=document.createElement(tag);e.textContent=text;root.append(e);return e;};
 add('h2','CAMS aerosol optical depth');
 add('p','Plan a column aerosol comparison for the selected site. Optical depth is dimensionless and wavelength-specific. Surface particulate concentration requires separate evidence.');
 const choose=(name:string,values:string[])=>{const label=add('label',name+' ');label.style.display='block';const s=document.createElement('select');s.setAttribute('aria-label',name);s.className='kit-control';s.style.cssText='max-width:100%;min-height:44px';for(const v of values){const o=document.createElement('option');o.value=v;o.textContent=v;s.append(o);}label.append(s);return s;};
 const species=choose('Aerosol component',['Total aerosol','Dust','Sea salt','Organic matter','Black carbon','Sulphate']);
 const wave=choose('Requested wavelength',['550 nm','Other wavelength — unqualified']);
 const site=choose('Aerosol site',['St. John’s','Whitbourne']);
 const selection=add('p','');const clock=add('p','No active forecast hour. CAMS validity remains unavailable.');
 const status=add('p','Unavailable. No qualified CAMS column field is retained.');status.setAttribute('role','status');
 const details=add('p','');
 const layer=add('button','Show aerosol layer') as HTMLButtonElement;layer.disabled=true;layer.className='kit-control';
 add('p','Run, release, receipt, revision, cell values, masks, coverage, age and uncertainty are unknown. No colour scale is shown without qualified numerical cells.');
 add('h3','Evidence needed');
 add('p','Retain an authorised CAMS forecast with accepted dataset licence, model cycle, field identity, wavelength, whole-column support, dimensionless units, grid and masks, initialization, valid time and complete receipt. Then validate the cached cell against its native field before enabling a layer.');
 const render=()=>{selection.textContent=`Requested ${species.value.toLowerCase()} at ${wave.value} for ${site.value}. Vertical support must be the whole atmospheric column.`;details.textContent=wave.value==='550 nm'?'550 nm is the documented comparison candidate. Field availability and licence remain unverified for this local cache.':'This wavelength has no qualified local field. Select 550 nm to inspect the documented candidate.';};
 species.onchange=wave.onchange=render;
 site.onchange=()=>{context.select({site:site.value==='Whitbourne'?'whitbourne':'st-johns'});render();};
 const off=context.subscribe(s=>{site.value=s.site==='whitbourne'?'Whitbourne':'St. John’s';render();});
 const offClock=providerClock.subscribe(s=>{if(!s.validUtc || !Number.isFinite(Date.parse(s.validUtc))){clock.textContent='No active forecast hour. CAMS validity remains unavailable.';return;}clock.textContent=`Selected forecast hour ${s.validUtc} (${local(s.validUtc)}, America/St_Johns). This is the map forecast reference. CAMS validity is unavailable.`;});
 const optics=add('button','Open optical conditions') as HTMLButtonElement;optics.className='kit-control';optics.onclick=()=>context.openPanel('m4-optics');
 const back=add('button','Back to source catalogue') as HTMLButtonElement;back.className='kit-control';back.onclick=()=>context.openPanel('m4-api');host.append(root);render();
 return()=>{off();offClock();root.remove();};
 }});
}} satisfies Extension;
