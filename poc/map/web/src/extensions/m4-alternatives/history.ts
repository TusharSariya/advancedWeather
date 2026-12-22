export function historyView(context:any,host:HTMLElement){
 const root=document.createElement('details');root.innerHTML='<summary>ERA5 historical reanalysis</summary><p>Historical records are retrospective. They do not describe the active forecast.</p>';
 const hour=document.createElement('select');hour.setAttribute('aria-label','ERA5 historical hour');
 const field=document.createElement('select');field.setAttribute('aria-label','ERA5 historical field');
 const output=document.createElement('p');output.setAttribute('role','status');
 const button=document.createElement('button');button.textContent='Read retained ERA5 history';
 for(const e of [hour,field,button])e.style.cssText='width:100%;min-height:44px;margin:4px 0';
 root.append(hour,field,button,output);host.append(root);
 const local=(t:string)=>new Intl.DateTimeFormat('en-CA',{timeZone:'America/St_Johns',dateStyle:'medium',timeStyle:'short'}).format(new Date(t));
 const value=(n:number|null)=>n===null?'unknown (masked)':String(n);
 let generation=0;
 let data:any=null,closed=false;let watched:any=null;const id='m4-era5-history';
 const clear=()=>{const map=context.basemap.getMap();if(map?.getLayer(id))map.removeLayer(id);if(map?.getSource(id))map.removeSource(id);};
 const bind=()=>{const m=context.basemap.getMap();if(m!==watched){watched?.off('style.load',draw);watched=m;m?.on('style.load',draw);}draw();};
 const ready=()=>{if(!closed)draw();};
 const draw=()=>{watched?.off('idle',ready);clear();if(!root.open||!data)return;const f=data.frames.find((f:any)=>f.valid===hour.value);if(!f)return;const j=Number(field.value),map=context.basemap.getMap();
 output.textContent=local(f.valid)+' Newfoundland time · '+f.valid+' · '+data.fields[j]+' · '+data.units[j]+' · receipt '+f.receipt+'. '+data.attribution+'. '+data.baselineDescription;
 if(map&&!map.isStyleLoaded())map.once('idle',ready);
 if(map?.isStyleLoaded()){map.addSource(id,{type:'geojson',data:{type:'FeatureCollection',features:f.cells.filter((c:any)=>c.values[j]!==null).map((c:any)=>({type:'Feature',properties:{value:c.values[j]},geometry:{type:'Polygon',coordinates:[[[c.lon-.125,c.lat-.125],[c.lon+.125,c.lat-.125],[c.lon+.125,c.lat+.125],[c.lon-.125,c.lat+.125],[c.lon-.125,c.lat-.125]]]}}))}});
 const bounds=j<4?[0,1]:j<6?[240,300]:[-20,20];
 map.addLayer({id,type:'fill',source:id,paint:{'fill-opacity':.7,'fill-color':['interpolate',['linear'],['get','value'],bounds[0],'#143756',bounds[1],'#f7e6aa']}});
 output.textContent+=' Legend dark blue '+bounds[0]+' to cream '+bounds[1]+' '+data.units[j]+'. 99 native cells. Masked cells transparent.';
 }
 const center=f.cells[49],baseline=data.baseline[49];
 output.textContent+=' Regional centre '+value(center.values[j])+' '+data.units[j]+'. Total cloud same-hour baseline '+value(baseline.value)+' from '+baseline.count+' years. Sample dates '+baseline.dates.join(', ')+'.';
 };
 button.onclick=async()=>{
  const token=++generation;
  data=null;clear();output.textContent='Reading local history…';
  try{
   const response=await fetch('/api/extensions/v1/m4_alternatives/history');
   if(!response.ok)throw Error();
   const next=await response.json();
   if(closed||token!==generation)return;
   if(next.status!=='historical-only'||!next.frames.length)throw Error();
   data=next;
   hour.replaceChildren(...data.frames.map((frame:any)=>new Option(local(frame.valid)+' · '+frame.valid,frame.valid)));
   field.replaceChildren(...data.fields.map((name:string,index:number)=>new Option(name,String(index))));
   draw();
  }catch{
   if(closed||token!==generation)return;
   data=null;clear();output.textContent='ERA5 history unavailable.';
  }
 };
 hour.onchange=draw;field.onchange=draw;root.ontoggle=()=>{if(!root.open){generation++;data=null;output.textContent='Read local history to inspect records.';}draw();};context.app.addEventListener('mapstate',bind);bind();
 return()=>{generation++;closed=true;clear();context.app.removeEventListener('mapstate',bind);watched?.off('style.load',draw);watched?.off('idle',ready);root.remove();};
}
