import type {ExtensionContext} from '../api';
export interface SourceView {
  title: string;
  purpose: string;
  status: string;
  reason: string;
  nextStep: string;
  reference?: {label:string; url:string};
}
export function mountSource(host:HTMLElement, context:ExtensionContext, source:SourceView):()=>void {
  const section=document.createElement('section');
  section.style.cssText='overflow-wrap:anywhere;line-height:1.6';
  const add=(tag:string,value:string)=>{const e=document.createElement(tag);e.textContent=value;section.append(e);return e;};
  add('h2',source.title);
  add('p',source.purpose);
  const status=add('p',source.status);status.setAttribute('role','status');
  status.style.cssText='border-left:3px solid #edcf83;padding:10px 14px;background:#19353e;border-radius:6px';
  add('p',source.reason);
  add('h3','What is needed');
  add('p',source.nextStep);
  if(source.reference){
    const url=new URL(source.reference.url);
    if(url.protocol==='https:'){const a=add('a',source.reference.label) as HTMLAnchorElement;a.href=url.href;a.target='_blank';a.rel='noopener noreferrer';}
  }
  const back=add('button','Back to source catalogue') as HTMLButtonElement;
  back.className='kit-control';back.style.marginTop='16px';
  back.onclick=()=>context.openPanel('m4-api');
  host.append(section);
  return ()=>section.remove();
}
