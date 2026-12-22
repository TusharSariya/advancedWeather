import type { ExtensionContext } from '../api';
import type { createPinStore, Pin } from './store';

/** The shared selection owns initialization; registration itself never writes it. */
export function bindPinSelection(
  context: Pick<ExtensionContext, 'subscribe' | 'select'>,
  store: ReturnType<typeof createPinStore>,
  examples: readonly Pin[],
) {
  let syncing = false;
  const stopSelection = context.subscribe(selection => {
    if (syncing || selection.site === store.snapshot().active?.id) return;
    syncing = true;
    try {
      const example = examples.find(pin => pin.id === selection.site);
      if (example) store.add(example.coordinates);
      else if (!store.select(selection.site)) store.select(null);
    } finally {
      syncing = false;
    }
  });
  let initial = true;
  const stopStore = store.subscribe(state => {
    if (initial) { initial = false; return; }
    if (syncing) return;
    syncing = true;
    try { context.select({ site: state.active?.id ?? null }); }
    finally { syncing = false; }
  });
  return () => { stopSelection(); stopStore(); };
}
