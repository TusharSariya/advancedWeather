import type { Extension } from '../api';
import { Marker, type Map as MapLibreMap } from 'maplibre-gl';
import './style.css';
import { guidancePanel } from './guidance';
export default {
  id:'m4-aurora', version:1,
  activate(context) {
    return context.panel({id:'m4-aurora',title:'Aurora evidence',group:'Evidence',mount(host) {
      const root=document.createElement('section');
      root.innerHTML='<h2>Aurora at setup</h2><p>Illustrative St. John’s (47.56, −52.71) and Whitbourne (47.42, −53.55). Regional evidence cannot establish local visibility.</p><label>Method <select><option>visual</option><option>camera</option><option>telescope</option></select></label><label>Readiness UTC <input aria-label="Readiness UTC" value="2026-12-22T15:10:00Z"></label><button>Read local evidence</button><button data-retained>Load retained real sample</button><p aria-live="polite"></p><div></div>';
      root.className='aurora-source';
      host.append(root); let generation=0, retainedSelection=true;
      const markers: Marker[]=[];
      let regional: {longitude:number;latitude:number;nativeIntensity:number}[]=[];
      const layerId='m4-aurora-grid';
      const removeGrid=()=>{const map=context.basemap.getMap();if(map?.getLayer(layerId))map.removeLayer(layerId);if(map?.getSource(layerId))map.removeSource(layerId);};
      let watchedMap: MapLibreMap | null=null;
      const clear=()=>{markers.splice(0).forEach(m=>m.remove());removeGrid();fit.disabled=true;fitRegion.disabled=true;rendered.textContent='Regional overlay unavailable.';};
      let points: {site:string;longitude:number;latitude:number;nativeIntensity:number}[]=[];
      const fit=document.createElement('button');fit.textContent='Fit OVATION points';fit.disabled=true;
      root.insertBefore(fit,root.querySelector('p[aria-live]'));
      const fitRegion=document.createElement('button');fitRegion.textContent='Fit OVATION region';fitRegion.disabled=true;
      const rendered=document.createElement('p');rendered.setAttribute('aria-live','polite');
      root.insertBefore(fitRegion,fit);root.insertBefore(rendered,fit);
      fit.onclick=()=>fitCells(points);
      fitRegion.onclick=()=>fitCells(regional);
      const fitCells=(cells: {longitude:number;latitude:number}[])=>{
        const map=context.basemap.getMap();if(!map||points.length!==2)return;
        const coords=cells.map(a=>[a.longitude>180?a.longitude-360:a.longitude,a.latitude]);
        const box=map.getContainer().getBoundingClientRect();
        const shell=context.app.querySelector('#extension-shell')?.getBoundingClientRect();
        const right=window.innerWidth>1000&&shell?Math.min(box.width*.5,Math.max(48,box.right-shell.left+36)):40;
        map.fitBounds([[Math.min(...coords.map(a=>a[0])),Math.min(...coords.map(a=>a[1]))],[Math.max(...coords.map(a=>a[0])),Math.max(...coords.map(a=>a[1]))]],{padding:{top:Math.min(90,box.height*.2),bottom:Math.min(70,box.height*.2),left:40,right},duration:0});
      };
      const draw=()=>{
        clear();const map=context.basemap.getMap();if(!map)return;
        if(watchedMap!==map){
          watchedMap?.off('style.load',draw);watchedMap?.off('idle',onIdle);
          watchedMap=map;map.on('style.load',draw);map.on('idle',onIdle);
        }
        fit.disabled=points.length!==2;fitRegion.disabled=!regional.length;
        if(regional.length && map.isStyleLoaded()){
          map.addSource(layerId,{type:'geojson',data:{type:'FeatureCollection',features:regional.map(a=>({type:'Feature',properties:{intensity:a.nativeIntensity},geometry:{type:'Polygon',coordinates:[[[a.longitude-.5,a.latitude-.5],[a.longitude+.5,a.latitude-.5],[a.longitude+.5,a.latitude+.5],[a.longitude-.5,a.latitude+.5],[a.longitude-.5,a.latitude-.5]]]}}))}});
          map.addLayer({id:layerId,type:'fill',source:layerId,paint:{'fill-color':['interpolate',['linear'],['get','intensity'],0,'#233e52',25,'#26695a',50,'#3dac61',75,'#a8da51',100,'#ffe978'],'fill-opacity':0.6,'fill-outline-color':'#70958b'}});
        }
        for(const a of points){
          const node=document.createElement('button');node.className='aurora-point';
          node.textContent='◉ '+a.nativeIntensity;
          node.setAttribute('aria-label',a.site+' OVATION intensity '+a.nativeIntensity);
          node.title=a.site+' · native grid point · historical OVATION';
          node.onclick=()=>{root.scrollIntoView({block:'nearest'});root.querySelector('table')?.focus();};
          markers.push(new Marker({element:node}).setLngLat([a.longitude>180?a.longitude-360:a.longitude,a.latitude]).addTo(map));
        }
      };
      const onIdle=()=>{
        const map=watchedMap;if(!map||!regional.length)return;
        if(!map.getLayer(layerId)){if(map.isStyleLoaded())draw();return;}
        const count=map.queryRenderedFeatures(undefined,{layers:[layerId]}).length;
        rendered.textContent=count ? 'Regional overlay visible on map.' : 'Regional overlay outside map view.';
      };
      context.app.addEventListener('mapstate',draw);
      root.style.cssText="overflow-wrap:anywhere;max-width:100%;";
      const local=(value:string)=>new Date(value).toLocaleString('en-CA',{timeZone:'America/St_Johns'})+' America/St_Johns';
      const status=root.querySelector('p[aria-live]')!, rows=root.querySelector('div')!;
      async function read(retained=retainedSelection) {
        retainedSelection=retained;
        const token=++generation; rows.replaceChildren(); points=[];regional=[];clear(); status.textContent='Reading local evidence…';
        const selection=context.getSelection();
        const q=new URLSearchParams({target:retained ? '2026-12-22T16:25:00Z' : selection.validUTC || '2026-12-23T01:30:00Z',setup:root.querySelector('input')!.value,cutoff:retained ? '2026-12-22T15:10:00Z' : selection.cutoff,method:root.querySelector('select')!.value});
        try {
          const response=await fetch('/api/extensions/v1/m4_aurora/evidence?'+q); const data=await response.json();
          if(token!==generation)return;
          if(!response.ok || !Array.isArray(data.rows))throw Error();
          status.textContent=data.outcome+' · '+data.method+' · '+new Date(data.setup).toLocaleString('en-CA',{timeZone:'America/St_Johns'})+' America/St_Johns';
          for(const row of data.rows) {
            const detail=document.createElement('details'),summary=document.createElement('summary');
            summary.textContent=`Row ${row.row} · ${row.name} · ${row.status}`;
            detail.append(summary);if(row.row===23)detail.open=true;
            const line=(label:string,value:unknown)=>{const p=document.createElement('p');p.textContent=label+': '+String(value);detail.append(p);};
            line('Role',row.role ?? 'Supporting evidence');line('Availability',row.reason);
            if(row.anchors){
              if(!Array.isArray(row.anchors)||row.anchors.length!==2||new Set(row.anchors.map((a: {site:string})=>a.site)).size!==2||
                row.anchors.some((a: {longitude:number;latitude:number;nativeIntensity:number})=>!Number.isFinite(a.longitude)||!Number.isFinite(a.latitude)||!Number.isFinite(a.nativeIntensity)||a.nativeIntensity<0||a.nativeIntensity>100||a.longitude<0||a.longitude>=360||Math.abs(a.latitude)>90))throw Error();
              if(!Array.isArray(row.regional)||row.regional.length!==272||row.regional.some((a: {longitude:number;latitude:number;nativeIntensity:number})=>!Number.isInteger(a.longitude)||!Number.isInteger(a.latitude)||a.longitude < -60||a.longitude > -45||a.latitude <42||a.latitude>58||!Number.isFinite(a.nativeIntensity)||a.nativeIntensity<0||a.nativeIntensity>100)||new Set(row.regional.map((a: {longitude:number;latitude:number})=>a.longitude+','+a.latitude)).size!==272)throw Error();
              regional=row.regional;points=row.anchors;draw();
              line('Map coverage','272 native grid samples from 60°W to 45°W and 42°N to 58°N. One-degree display cells centred on provider coordinates. No interpolation.');
              line('Legend','OVATION native intensity 0–100. Dark blue 0, green 50, yellow 100. Zero values remain visible.');
              line('Replay','Historical sample at '+local(row.valid));
              detail.open=true;
              line('Source','NOAA / NWS Space Weather Prediction Center · OVATION');
              line('Interpretation','Native model intensity, 0–100. Not calibrated local visibility or observing success probability. Driver method unknown.');
              for(const [label,key] of [['Observation','observationUtc'],['Forecast','valid'],['Original receipt','originalReceipt'],['Indexed receipt','receipt']] as const) if(row[key])line(label,local(row[key]));
              line('Setup',local(data.setup));line('Observation age at setup',row.observationAgeMinutes+' minutes');
              line('Provider release',row.release ? local(row.release) : 'Unknown');
              const table=document.createElement('table');table.style.width='100%';table.tabIndex=0;
              const caption=document.createElement('caption');caption.textContent='Nearest native grid points';table.append(caption);
              const tr=document.createElement('tr');for(const name of ['Town','Grid lon / lat','Intensity']){const th=document.createElement('th');th.textContent=name;tr.append(th);}table.append(tr);
              for(const a of row.anchors){const tr=document.createElement('tr');for(const value of [a.site,`${a.longitude}° / ${a.latitude}°`,a.nativeIntensity]){const td=document.createElement('td');td.textContent=String(value);tr.append(td);}table.append(tr);}detail.append(table);
            }
            rows.append(detail);
          }
        } catch {if(token===generation){points=[];regional=[];clear();rows.replaceChildren();status.textContent='Evidence unavailable. Repair local input and retry. No provider fetch was attempted.';}}
      }
      root.querySelector('button')!.onclick=()=>void read();
      root.querySelector('input')!.oninput=()=>{generation++;points=[];regional=[];clear();rows.replaceChildren();status.textContent='Readiness changed. Read local evidence to check coverage.';}; root.querySelector('select')!.onchange=()=>void read();
      root.querySelector<HTMLButtonElement>('[data-retained]')!.onclick=()=>void read(true);

      const off=context.subscribe(()=>{if(!retainedSelection){generation++;points=[];regional=[];clear();rows.replaceChildren();status.textContent='Selection changed. Read local evidence to update.';}});
      status.textContent='Local evidence only. Read to inspect source availability. Camera, visual and telescope outcomes remain distinct and unknown.';
      void read(true);
      const closeGuidance=guidancePanel(host);
      return ()=>{closeGuidance();generation++;off();watchedMap?.off('style.load',draw);watchedMap?.off('idle',onIdle);clear();context.app.removeEventListener('mapstate',draw);root.remove();};
    }});
  }
} satisfies Extension;
