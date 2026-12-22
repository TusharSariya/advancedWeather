import type { Extension } from '../api';
import { panel, textElement } from '../kit/primitives';
import { mountWind } from './layer';
export default {
  id: 'wind', version: 1,
  activate(context) {
    return context.panel({ id: 'wind', title: 'Wind movement', group: 'Weather', mount(host) {
      const view = panel('Wind movement', 'Simulated surface wind, not predicted cloud motion. Static arrows point toward movement; dots indicate calm.');
      const status = textElement('p', 'Loading simulated wind…'); status.setAttribute('role','status'); status.dataset.windStatus = '';
      const scale = textElement('p','Animation scale: 1 second = 600 physical seconds. Geographic displacement follows map zoom. Arrow length is symbolic.');
      const button = document.createElement('button'); button.className = 'kit-control'; button.textContent = 'Animate particles';
      view.append(status,scale,button); host.append(view);
      const layer = mountWind(context, message => status.textContent = message);
      const media = matchMedia('(prefers-reduced-motion: reduce)'); let running = false;
      const stop = () => { running = false; layer.setAnimated(false); button.textContent = 'Animate particles'; };
      button.onclick = () => { running = !running; layer.setAnimated(running); button.textContent = running ? 'Pause particles' : 'Animate particles'; };
      media.addEventListener('change',stop);
      return () => { media.removeEventListener('change',stop); button.onclick = null; layer.dispose(); };
    }});
  },
} satisfies Extension;
