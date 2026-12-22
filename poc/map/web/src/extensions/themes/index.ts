import type { Extension } from '../api';
import { panel, textElement } from '../kit/primitives';
import './themes.css';

export type Theme = 'original' | 'dark' | 'red';
export default {
  id: 'themes', version: 1,
  activate(context) {
    let theme: Theme = 'original';
    let schematic = false;
    const apply = () => {
      context.app.dataset.theme = theme;
      context.app.dataset.themeSchematic = String(schematic);
    };
    const unregister = context.panel({
      id: 'themes', title: 'Night display', group: 'Display',
      mount(host) {
        const view = panel('Night display', 'In-memory display preference. Screen brightness and adaptation are not measured.');
        const label = textElement('label', 'Display mode');
        const select = document.createElement('select');
        select.className = 'kit-control';
        for (const [value, title] of [['original', 'Original'], ['dark', 'Dark'], ['red', 'Red light']]) {
          const option = document.createElement('option');
          option.value = value; option.textContent = title; select.append(option);
        }
        select.value = theme;
        label.append(select);
        const fallbackLabel = textElement('label', ' Dark schematic fallback (hide imagery; retain site markers and attribution)');
        const fallback = document.createElement('input');
        fallback.type = 'checkbox'; fallback.checked = schematic;
        fallbackLabel.prepend(fallback);
        const status = textElement('p', '', 'kit-muted');
        status.setAttribute('role', 'status');
        const update = () => {
          theme = select.value as Theme; schematic = fallback.checked; apply();
          status.textContent = schematic
            ? 'Schematic only: geographic imagery and weather colours are hidden. Use numeric readings and evidence labels.'
            : 'Map colours are dimmed for display only. Use numeric readings and evidence labels, not colour alone. If a style is unsupported, select the dark schematic fallback.';
        };
        select.addEventListener('change', update);
        fallback.addEventListener('change', update);
        view.append(label, fallbackLabel, status);
        host.append(view); update();
        return () => {
          select.removeEventListener('change', update);
          fallback.removeEventListener('change', update);
        };
      },
    });
    return () => {
      unregister(); delete context.app.dataset.theme; delete context.app.dataset.themeSchematic;
    };
  },
} satisfies Extension;
