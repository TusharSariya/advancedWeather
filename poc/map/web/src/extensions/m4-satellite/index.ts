import type {
  Extension
}
from '../api';
import type {
  Map as MapView
}
from 'maplibre-gl';
type Cell={
  lat_lon:[number,number]|null;
  corners:number[][]|null;
  value:number|null;
  dqf:number|null
}
;
type Product={
  field:string;
  units:string;
  receipt:string;
  source:string;
  sha256:string;
  metadata:{
    time_coverage_start:string;
    time_coverage_end:string
  }
  ;
  grid_5x5:Cell[][]
}
;
type Comparison={
  utc:string;
  assumption:string;
  shifts:{
    height_m:number;
    east_km:number;
    north_km:number;
    target_flat_east_km:number
  }[]
}
;
export default {
  id:'m4-satellite',version:1,activate(context){
    return context.panel({
      id:'m4-satellite',title:'Satellite scans',group:'Evidence',mount(host){
        const root=document.createElement('section');
        root.style.cssText='overflow-wrap:anywhere;max-width:100%';
        root.innerHTML='<h2>Retained GOES-19 scans</h2><p>Historical samples near St. John’s. Lower cloud and fog remain unknown.</p><button>Read retained scans</button><label>Scan and product <select aria-label="Satellite product"></select></label><button data-fit>Fit native samples</button><label>Assumed height <select aria-label="Satellite assumed height"></select></label><label>Motion horizon <select aria-label="Satellite motion horizon"><option>15 minutes</option><option>30 minutes</option><option>60 minutes</option><option>120 minutes</option></select></label><p data-motion>Motion unavailable across the retained scan gaps.</p><p data-height></p><p aria-live="polite"></p><div></div>';
        host.append(root);
        const select=root.querySelector<HTMLSelectElement>('[aria-label="Satellite product"]')!,height=root.querySelector<HTMLSelectElement>('[aria-label="Satellite assumed height"]')!,status=root.querySelector('p[aria-live]')!,detail=root.querySelector('div')!;
        let products:Product[]=[],comparisons:Comparison[]=[],generation=0,drawing=false,observed:MapView|undefined;
        const id='m4-satellite-cells';
        const clear=()=>{
          drawing=true;
          try{
            if(observed?.getLayer(id))observed.removeLayer(id);
            if(observed?.getSource(id))observed.removeSource(id);
            root.dataset.renderedCells='0';
          }
          finally{
            drawing=false;
          }
        }
        ;
        const draw=()=>{
          if(drawing)return;
          const map=context.basemap.getMap();
          if(map!==observed){
            clear();
            observed?.off('styledata',draw);
            observed=map??undefined;
            observed?.on('styledata',draw);
          }
          const p=products[select.selectedIndex];
          if(!map||!map.isStyleLoaded()||!p)return;
          if(map.getLayer(id))return;
          const features=p.grid_5x5.flat().filter(c=>c.corners&&c.dqf===0&&c.value!==null).map(c=>({
            type:'Feature' as const,properties:{
              value:c.value
            }
            ,geometry:{
              type:'Polygon' as const,coordinates:[c.corners!]
            }
          }
          ));
          drawing=true;
          try{
            map.addSource(id,{
              type:'geojson',data:{
                type:'FeatureCollection',features
              }
            }
            );
            map.addLayer({
              id,type:'fill',source:id,paint:{
                'fill-color':p.field==='ACM'?['match',['get','value'],0,'#63c9ec',1,'#9ddde9',2,'#ffca7e',3,'#b970d2','#aaaaaa']:['interpolate',['linear'],['get','value'],p.field==='CMI'?200:0,'#273980',p.field==='CMI'?300:14000,'#f8bb53'],'fill-opacity':0.7,'fill-outline-color':'#ffffff'
              }
            }
            );
            root.dataset.renderedCells=String(features.length);
          }
          finally{
            drawing=false;
          }
        }
        ;
        const sensitivity=()=>{
          const p=products[select.selectedIndex],c=comparisons.find(c=>c.utc===p?.metadata.time_coverage_start),s=c?.shifts[height.selectedIndex];
          root.querySelector('[data-height]')!.textContent=s?`Assumed ${s.height_m.toFixed(0)} m layer. Satellite correction east ${s.east_km.toFixed(2)} km, north ${s.north_km.toFixed(2)} km. Flat 10° eastward observer ray ${s.target_flat_east_km.toFixed(2)} km. Zenith range tends to zero. ${c!.assumption}. Cloud base and opacity unknown.`:'Height sensitivity unavailable.';
        }
        ;
        const render=()=>{
          clear();
          detail.replaceChildren();
          height.replaceChildren();
          const p=products[select.selectedIndex];
          if(!p)return;
          const time=(s:string)=>new Date(s).toLocaleString('en-CA',{
            timeZone:'America/St_Johns'
          }
          )+' America/St_Johns';
          for(const value of [p.field+' · '+p.units,'Scan '+time(p.metadata.time_coverage_start)+' to '+time(p.metadata.time_coverage_end),'Receipt '+time(p.receipt),'Source '+p.source,'SHA-256 '+p.sha256,'25 native pixel footprints. DQF 0 only. ACM 0 clear, 1 probably clear, 2 probably cloudy, 3 cloudy. CMI color 200–300 K. HT color 0–14000 m.']){
            const line=document.createElement('p');
            line.textContent=value;
            detail.append(line);
          }
          for(const s of comparisons.find(c=>c.utc===p.metadata.time_coverage_start)?.shifts??[]){
            const o=document.createElement('option');
            o.textContent=s.height_m.toFixed(0)+' m';
            height.append(o);
          }
          sensitivity();
          draw();
        }
        ;
        select.onchange=render;
        height.onchange=sensitivity;
        context.app.addEventListener('mapstate',draw);
        root.querySelector<HTMLSelectElement>('[aria-label="Satellite motion horizon"]')!.onchange=e=>{
          root.querySelector('[data-motion]')!.textContent=`${(e.target as HTMLSelectElement).value} motion unavailable. Retained scans are separated by hours. No interpolation or extrapolation applied.`;
        }
        ;
        root.querySelector<HTMLButtonElement>('[data-fit]')!.onclick=()=>context.basemap.getMap()?.fitBounds([[-53.3,47.1],[-52.2,48]],{
          padding:40,duration:0
        }
        );
        root.querySelector('button')!.onclick=async()=>{
          const token=++generation;
          clear();
          products=[];
          select.replaceChildren();
          detail.replaceChildren();
          height.replaceChildren();
          sensitivity();
          status.textContent='Reading local native records…';
          try{
            const response=await fetch('/api/extensions/v1/m4_satellite/evidence');
            const data=await response.json();
            if(token!==generation)return;
            if(!response.ok||!Array.isArray(data.objects)||data.objects.length!==9||!Array.isArray(data.comparisons)||data.comparisons.length!==3)throw Error();
            products=data.objects;
            comparisons=data.comparisons;
            for(const p of products){
              if(p.grid_5x5.flat().length!==25||p.grid_5x5.flat().some(c=>c.value!==null&&!Number.isFinite(c.value)||c.corners?.some(x=>x.length!==2||!Number.isFinite(x[0])||!Number.isFinite(x[1])||Math.abs(x[0])>180||Math.abs(x[1])>90)))throw Error();
              const option=document.createElement('option');
              option.textContent=p.metadata.time_coverage_start+' · '+p.field;
              select.append(option);
            }
            status.textContent='Nine retained products · NOAA GOES-R ABI · historical replay';
            render();
          }
          catch{
            if(token===generation){
              products=[];
              comparisons=[];
              clear();
              select.replaceChildren();
              height.replaceChildren();
              sensitivity();
              detail.replaceChildren();
              status.textContent='Satellite data unavailable or expired. No provider request was made.';
            }
          }
        }
        ;
        for(const control of root.querySelectorAll<HTMLElement>('button,select'))control.style.cssText='min-height:44px;max-width:100%';
        draw();
        return()=>{
          generation++;
          clear();
          observed?.off('styledata',draw);
          context.app.removeEventListener('mapstate',draw);
          root.remove();
        }
        ;
      }
    }
    )
  }
} satisfies Extension;
