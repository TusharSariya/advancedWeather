import type { Extension } from "../api";
import { BlendCache } from "../blend/model";
import { mountRaster, type Raster } from "../cloud/raster";
import { fieldStyle } from "../cloud/model";
import { frameForUTC, sampleRaster, specs, type Field, type Scenario } from "../fields/client";
import { panel, textElement as el } from "../kit/primitives";
export interface ComparisonSelection { version: 1; scenarios: [Scenario, Scenario]; field: Field; validUTC: string | null; site: string | null }
export default {
  id: "weatherdemo", version: 1,
  activate(context) {
    return context.panel({id:"weatherdemo", title:"Compare weather", group:"Weather", mount(host) {
      const root = panel("Compare weather", "Simulated inputs, not observations. Release and actual availability unknown.");
      root.classList.add("weatherdemo");
      const style = el("style", ".weatherdemo{overflow-wrap:anywhere}.weatherdemo label{display:block;margin:12px 0}.weatherdemo select,.weatherdemo button{min-height:44px;max-width:100%}.weatherdemo table{width:100%;border-collapse:collapse}.weatherdemo td,.weatherdemo th{padding:8px;border-bottom:1px solid #637586;text-align:left}.weatherdemo :focus-visible{outline:2px solid #edcf83;outline-offset:3px}");
      const choose = (name:string, options:string[]) => {
        const label=el("label",name), select=el("select","");
        options.forEach(v=>select.add(new Option(v,v)));label.append(select);root.append(label);return select;
      };
      const a=choose("Left scenario",["A","B"]), b=choose("Right scenario",["B","A"]);
      const field=choose("Shared field",["cloud_total","cloud_low","cloud_middle","cloud_high","fog","visibility","wind_east","wind_north"]);
      const side=choose("Map scenario",["Left","Right"]);
      const site=choose("Shared site",["Select a site","st-johns","whitbourne"]);
      site.onchange=()=>context.select({site:site.value==="Select a site"?null:site.value});
      const status=el("p",""); status.setAttribute("role","status");
      const table=el("table","");table.innerHTML="<caption>Same cell, valid time and units</caption><thead><tr><th scope='col'>Left</th><th scope='col'>Right</th></tr></thead><tbody><tr><td data-side='left'></td><td data-side='right'></td></tr></tbody>";
      const difference=el("p",""); difference.dataset.difference="";
      for(const [id,title] of [["profiles","Inspect time and altitude"],["wind","Inspect wind movement"],["blend","Inspect blended layers"]]) {
        const button=el("button",title);button.onclick=()=>context.openPanel(id);root.append(button);
      }
      root.append(style,status,table,difference);host.append(root);
      const cache=new BlendCache(), renderer=mountRaster(context,"weatherdemo-raster");
      let generation=0, controller:AbortController|undefined, data:(Raster|undefined)[]=[];
      let current=context.getSelection();
      const publish=()=>{
        const detail:ComparisonSelection={version:1,scenarios:[a.value as Scenario,b.value as Scenario],field:field.value as Field,validUTC:current.validUTC,site:current.site};
        root.dataset.selection=JSON.stringify(detail);
        context.app.dispatchEvent(new CustomEvent("weathercomparison",{detail}));
      };
      function render() {
        const cell=current.site==="st-johns"?[234,198]:current.site==="whitbourne"?[209,204]:null;
        const values=data.map(r=>r&&cell?sampleRaster(r,cell[0],cell[1]):null);
        table.querySelectorAll("td").forEach((td,i)=>td.textContent=`${i===0?a.value:b.value}: ${values[i]??"Unavailable"} ${specs[field.value as Field][0]}`);
        difference.textContent=values[0]!=null&&values[1]!=null?`Left minus right: ${(values[0]-values[1]).toFixed(1)} ${specs[field.value as Field][0]==="%"?"percentage points":specs[field.value as Field][0]}`:"Difference unavailable until both fields are ready.";
        renderer.clear();
        const raster=data[side.value==="Left"?0:1];
        if(raster) try {renderer.show(raster,fieldStyle(field.value as Field));} catch {status.textContent+=" · Rendering unavailable; numeric data retained";}
      }
      async function update() {
        const epoch=++generation;controller?.abort();controller=new AbortController();data=[undefined,undefined];current=context.getSelection();
        site.value=current.site??"Select a site";publish();render();
        status.textContent=`${current.validUTC??"No valid time"} · Shared map viewport · ${side.value} scenario`;
        if(context.app.dataset.replayMode||current.source==="retained-m1"){status.textContent="Unavailable in M1 replay";return;}
        let frame:number;try{frame=frameForUTC(current.validUTC??"");}catch{status.textContent="Unavailable valid time";return;}
        await Promise.all([a.value,b.value].map(async(s,i)=>{
          try { const result=await cache.get(s as Scenario,frame,field.value as Field,controller!.signal);if(epoch===generation){data[i]=result;render();}}
          catch {if(epoch===generation){status.textContent+=` · ${i===0?"Left":"Right"} data unavailable`;render();}}
        }));
      }
      a.onchange=b.onchange=field.onchange=()=>void update();side.onchange=render;
      const unsubscribe=context.subscribe(()=>void update());
      const redraw=()=>render();context.app.addEventListener("mapstate",redraw);
      return ()=>{generation++;controller?.abort();unsubscribe();context.app.removeEventListener("mapstate",redraw);renderer.dispose();cache.clear();root.remove();};
    }});
  }
} satisfies Extension;
