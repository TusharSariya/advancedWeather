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
      fetch('/api/extensions/v1/m4_observations/evidence',{signal:controller.signal}).then(r=>{if(!r.ok) throw Error('unavailable'); return r.json();}).then(data=>{
        if(data.version!==1 || !Array.isArray(data.sources)) throw Error('invalid evidence');
        summary.textContent = `${data.baseline} St. John’s (47.56, −52.71) and Whitbourne (47.42, −53.55): current station reports unavailable. Sensor heights, age, native flags and complete receipt unknown. No observation markers can be verified.`;
        for(const source of data.sources) {
          const p = document.createElement('p'); p.textContent = `${source.id}: ${source.status}. ${source.reason}`; section.append(p);
        }
      }).catch(()=>{if(!controller.signal.aborted) summary.textContent='Local evidence unavailable. No station or site outcome inferred.';});
      return ()=>{controller.abort(); section.remove();};
    }});
  }
} satisfies Extension;
