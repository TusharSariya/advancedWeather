import type { Extension } from '../api';
export default {
  id: 'm4-observations', version: 1,
  activate(context) {
    return context.panel({id:'m4-observations',title:'Station evidence',group:'Weather',mount(host) {
      const section = document.createElement('section');
      const heading = document.createElement('h2'); heading.textContent = 'Station, marine and upper-air evidence';
      const summary = document.createElement('p');
      summary.textContent = 'Loading local evidence states. No provider requests.';
      section.append(heading,summary); host.append(section);
      const controller = new AbortController();
      fetch('/api/extensions/v1/m4_observations/archive',{signal:controller.signal}).then(r=>{if(!r.ok) throw Error('unavailable'); return r.json();}).then(data=>{
        if(data.version!==1 || !Array.isArray(data.sources)) throw Error('invalid evidence');
        const station = data.stations?.[0];
        summary.textContent = station ? `${data.attribution}. ${station.station}: ${station.temperatureC ?? 'unknown'} °C; visibility ${station.visibilityKm ?? 'unknown'} km. Valid ${new Date(station.validUtc).toLocaleString('en-CA',{timeZone:'America/St_Johns'})} America/St_Johns (${station.validUtc}). Receipt ${station.fullReceiptUtc}. ${station.status}; age ${Math.round(station.ageSeconds/3600)} hours. Validation-only archive, never departure input. Sensor height unknown; native flags ${JSON.stringify(station.nativeFlags)}. Blank flags do not independently verify QC. St. John’s ${station.distanceKm['st-johns']} km; Whitbourne ${station.distanceKm.whitbourne} km. Station proxy, not site outcome.` : 'Local archive unavailable. No station or site outcome inferred.';
        if(station) {
          const svg=document.createElementNS('http://www.w3.org/2000/svg','svg');
          svg.setAttribute('viewBox','0 0 320 140'); svg.setAttribute('role','img'); svg.setAttribute('aria-label','Station location relative to St. John’s and Whitbourne');
          for(const point of [{lat:47.56,lon:-52.71,label:'St. John’s'},{lat:47.42,lon:-53.55,label:'Whitbourne'},{lat:station.latitude,lon:station.longitude,label:'CYYT archive'}]) {
            const x=25+(point.lon+53.55)*290,y=110-(point.lat-47.42)*350;
            const circle=document.createElementNS(svg.namespaceURI,'circle'); circle.setAttribute('cx',String(x));circle.setAttribute('cy',String(y));circle.setAttribute('r','4');circle.setAttribute('fill','currentColor');
            const text=document.createElementNS(svg.namespaceURI,'text');text.setAttribute('x',String(Math.min(x,230)));text.setAttribute('y',String(y-9));text.setAttribute('font-size','11');text.setAttribute('fill','currentColor');text.textContent=point.label;svg.append(circle,text);
          }
          section.append(svg);
        }
        for(const source of data.sources) {
          const p = document.createElement('p'); p.textContent = `${source.id}: ${source.status}. ${source.reason}`; section.append(p);
        }
      }).catch(()=>{if(!controller.signal.aborted) summary.textContent='Local evidence unavailable. No station or site outcome inferred.';});
      return ()=>{controller.abort(); section.remove();};
    }});
  }
} satisfies Extension;
