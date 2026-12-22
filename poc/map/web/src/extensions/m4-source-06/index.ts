import type { Extension } from '../api';
import { providerClock, local } from '../m3-clock/model';

export default {
  id: 'm4-source-06', version: 1,
  activate(context) {
    return context.panel({id:'m4-source-06',title:'Canadian ensembles',group:'Forecast',mount(host) {
      const root=document.createElement('section');
      root.style.cssText='overflow-wrap:anywhere;line-height:1.6';
      const add=(tag:string,text:string,parent:HTMLElement=root)=>{
        const node=document.createElement(tag);node.textContent=text;parent.append(node);return node;
      };
      add('h2','Canadian ensembles: GEPS and REPS');
      add('p','Inspect product readiness for cloud comparison. No qualified Canadian ensemble run is retained. This view leaves the active map and forecast unchanged.');
      const selection=(name:string,options:string[])=>{
        const label=add('label',name+' ');label.style.display='block';
        const select=document.createElement('select');select.setAttribute('aria-label',name);
        select.className='kit-control';select.style.cssText='min-height:44px;max-width:100%;margin:8px 0';
        for(const value of options){const option=document.createElement('option');option.value=value;option.textContent=value;select.append(option);}
        label.append(select);return select;
      };
      const product=selection('Inspect Canadian product',['GEPS','REPS']);
      const field=selection('Canadian cloud field',['Total cloud','Low cloud','Middle cloud','High cloud']);
      const output=add('div','');output.setAttribute('aria-live','polite');
      const render=()=>{
        output.replaceChildren();
        const name=product.value;
        add('h3',name+' · edition unverified',output);
        add('p',`${field.value}: unavailable for ${name}. No verified member field, manifest or receipt is retained.`,output);
        const list=add('dl','',output);
        for(const [key,value] of [
          ['Provider / product',`ECCC / ${name}`],['Native grid and town cell','Unverified at St. John’s and Whitbourne'],
          ['Forecast horizon / member count','Unknown'],['Cloud units / spread / masks','Unavailable; no statistics computed'],
          ['Initialization / release / complete receipt','Unknown / unknown / unknown'],['Validity / age / uncertainty','Unavailable / unknown / unmeasured'],
        ]){add('dt',key,list);const detail=add('dd',value,list);detail.style.marginLeft='12px';}
        add('p',name==='GEPS'
          ? 'Member GRIB2 via AMQP or retained files is the documented candidate route. Probability imagery cannot supply a member trajectory. A future 15 km GEPS grid is an expectation, not verified native resolution.'
          : 'Retirement status: planned withdrawal in early February 2028, according to the December 2026 ECCC notice reviewed locally on 2026-12-22. This is not evidence of a current run or completed retirement.',output);
      };
      product.onchange=render;field.onchange=render;render();
      const run=selection('Canadian forecast run',['GEPS · no qualified run','REPS · no qualified run']);
      run.disabled=true;
      product.onchange=()=>{run.selectedIndex=product.selectedIndex;render();};
      add('p','To enable runs: retain a qualified product/version manifest with cloud parameter, units, grid, member IDs, complete receipt and shared UTC valid hour. Compare each product only against its own manifest; never transfer members or statistics between GEPS and REPS.');
      const clock=add('p','Active forecast time unavailable. Canadian comparison remains unavailable.');
      const off=providerClock.subscribe(state=>{
        clock.textContent=state.validUtc
          ? `Active map reference: ${state.validUtc} (${local(state.validUtc)}, America/St_Johns). No Canadian run matches this hour; this is not Canadian forecast validity.`
          : 'Active forecast time unavailable. Canadian comparison remains unavailable.';
      });
      add('h3','Dated source information');
      add('p','Local review: 2026-12-22. The December 2026 notice supersedes the inventory’s autumn 2027 expectation. These are documentation dates, not forecast times.');
      const link=add('a','Read December 2026 ECCC notices') as HTMLAnchorElement;
      link.href='https://comm.collab.science.gc.ca/mailman3/hyperkitty/list/dd_info%40comm.collab.science.gc.ca/2026/12/';link.target='_blank';link.rel='noopener noreferrer';
      const back=add('button','Back to source catalogue') as HTMLButtonElement;
      back.className='kit-control';back.style.cssText='display:block;min-height:44px;margin-top:16px';back.onclick=()=>context.openPanel('m4-api');
      host.append(root);
      return()=>{off();root.remove();};
    }});
  }
} satisfies Extension;
