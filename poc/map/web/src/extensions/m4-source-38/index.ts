import type {Extension} from '../api';
export default {id:'m4-source-38',version:1,activate(context){
  const shell=context.app.querySelector('#extension-shell')!;
  let entry:HTMLButtonElement|undefined;
  let requested=false;
  const observer=new MutationObserver(()=>{
    const section=Array.from(shell.querySelectorAll('section')).find(s=>s.querySelector('h2')?.textContent==='Fictional validation outcomes');
    const allowed=section?.querySelector('pre')?.textContent?.startsWith('Records:');
    if(!allowed){entry?.remove();entry=undefined;return;}
    if(!entry?.isConnected){entry=document.createElement('button');entry.textContent='Inspect paired outcomes';entry.style.minHeight='44px';entry.onclick=()=>{requested=true;context.openPanel('m4-source-38');};section!.append(entry);}
  });
  observer.observe(shell,{childList:true,subtree:true,characterData:true});
  const unregister=context.panel({id:'m4-source-38',title:'Private paired outcomes',mount(host){
    const root=document.createElement('section');root.style.cssText='line-height:1.6;overflow-wrap:anywhere';
    const add=(tag:string,text:string)=>{const e=document.createElement(tag);e.textContent=text;root.append(e);return e;};
    add('h2','Fictional paired outcomes');
    add('p','Fictional post-trip evidence. Methods retain separate labels and denominators. Forecast inputs remain unchanged.');
    const status=add('p','Checking local authorization…');status.setAttribute('role','status');
    const body=add('div','');
    const back=add('button','Return to validation');back.style.minHeight='44px';back.onclick=()=>context.openPanel('m4-validation');
    host.append(root);
    let generation=0,withdrawn=false;
    const controller=new AbortController();
    async function check(){
      const token=++generation;body.replaceChildren();
      try{
        const r=await fetch('/api/extensions/v1/m4_validation/quality',{cache:'no-store',signal:controller.signal});
        const d=await r.json();
        if(token!==generation||withdrawn)return;
        if(!r.ok||d.synthetic!==true)throw Error();
        status.textContent='Fictional consent active for this view.';
        const label=document.createElement('label');label.textContent='Observing method';
        const select=document.createElement('select');select.setAttribute('aria-label','Observing method');select.style.cssText='display:block;min-height:44px;width:100%';
        for(const name of ['Camera','Visual','Telescope'])select.add(new Option(name,name));
        label.append(select);
        const detail=document.createElement('p');
        const render=()=>{detail.textContent=select.value==='Camera'?'Fictional camera detection. One eligible labelled interval, one detection. Paired comparison coverage missing. Target direction unverified. Calibration and label provenance are demonstration assumptions. Interval 2026-12-20 00:00–00:10 UTC.':'Fictional '+select.value.toLowerCase()+' outcome unknown. Zero eligible labelled intervals. Missing coverage is unknown. Target direction, calibration and label provenance unavailable.';};
        select.onchange=render;render();
        const withdraw=document.createElement('button');withdraw.textContent='Withdraw demonstration consent';withdraw.style.minHeight='44px';
        withdraw.onclick=()=>{withdrawn=true;++generation;body.replaceChildren();status.textContent='Consent withdrawn. Protected details cleared.';};
        const refresh=document.createElement('button');refresh.textContent='Recheck local authorization';refresh.style.minHeight='44px';refresh.onclick=()=>void check();
        body.append(label,detail,withdraw,refresh);
      }catch{if(token===generation&&!controller.signal.aborted)status.textContent='Local authorization unavailable. Protected details cleared.';}
    }
    if(requested){requested=false;void check();}else status.textContent='Open paired outcomes from the authorized local validation view.';
    return()=>{++generation;controller.abort();root.remove();};
  }});
  return()=>{observer.disconnect();entry?.remove();unregister();};
}} satisfies Extension;
