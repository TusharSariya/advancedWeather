import type {Extension} from '../api';
export default {id:'m4-source-53',version:1,activate(context){
  const shell=context.app.querySelector('#extension-shell')!;
  let entry:HTMLButtonElement|undefined;
  let requested=false;
  const observer=new MutationObserver(()=>{
    const section=Array.from(shell.querySelectorAll('section')).find(s=>s.querySelector('h2')?.textContent==='Fictional validation outcomes');
    const allowed=section?.querySelector('pre')?.textContent?.startsWith('Records:');
    if(!allowed){entry?.remove();entry=undefined;return;}
    if(!entry?.isConnected){entry=document.createElement('button');entry.textContent='Inspect fictional trip timeline';entry.style.minHeight='44px';entry.onclick=()=>{requested=true;context.openPanel('m4-source-53');};section!.append(entry);}
  });
  observer.observe(shell,{childList:true,subtree:true,characterData:true});
  const unregister=context.panel({id:'m4-source-53',title:'Private trip timeline',mount(host){
    const root=document.createElement('section');root.style.cssText='line-height:1.6;overflow-wrap:anywhere';
    const add=(tag:string,text:string)=>{const e=document.createElement(tag);e.textContent=text;root.append(e);return e;};
    add('h2','Fictional trip timeline');
    add('p','Fictional departure snapshot. Times are minutes after departure, held only in this view. Access status and observing outcome remain unknown.');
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
        const label=document.createElement('label');label.textContent='Fictional trip scenario';
        const select=document.createElement('select');select.setAttribute('aria-label','Fictional trip scenario');select.style.cssText='display:block;min-height:44px;width:100%';
        for(const name of ['Delayed setup','Setup unrecorded'])select.add(new Option(name,name));
        label.append(select);
        const detail=document.createElement('p');
        const render=()=>{
          const plan={arrival:30,parked:35,ready:50,teardown:110,returned:150};
          const actual={arrival:40,parked:45,ready:select.value==='Delayed setup'?65:null,teardown:110,returned:155};
          const planned=plan.teardown-plan.ready;
          const available=actual.ready===null?null:actual.teardown-actual.ready;
          detail.textContent=`Fictional frozen plan · arrival ${plan.arrival}, parked ${plan.parked}, setup complete ${plan.ready}, teardown starts ${plan.teardown}, return ${plan.returned} minutes after departure. Planned observing window ${planned} minutes. Fictional actual · arrival ${actual.arrival}, parked ${actual.parked}, setup complete ${actual.ready===null?'unknown':actual.ready}, teardown starts ${actual.teardown}, return ${actual.returned} minutes after departure. ${available===null?'Actual observing window unknown. Lost minutes unknown.':`Actual observing window ${available} minutes. Lost minutes ${planned-available}.`} Access failures unrecorded. Observing outcome unknown.`;
        };
        select.onchange=render;render();
        const withdraw=document.createElement('button');withdraw.textContent='Withdraw demonstration consent';withdraw.style.minHeight='44px';
        withdraw.onclick=()=>{withdrawn=true;++generation;body.replaceChildren();status.textContent='Consent withdrawn. Protected details cleared.';};
        const refresh=document.createElement('button');refresh.textContent='Recheck local authorization';refresh.style.minHeight='44px';refresh.onclick=()=>void check();
        body.append(label,detail,withdraw,refresh);
      }catch{if(token===generation&&!controller.signal.aborted)status.textContent='Local authorization unavailable. Protected details cleared.';}
    }
    if(requested){requested=false;void check();}else status.textContent='Open trip timeline from the authorized local validation view.';
    return()=>{++generation;controller.abort();root.remove();};
  }});
  return()=>{observer.disconnect();entry?.remove();unregister();};
}} satisfies Extension;
