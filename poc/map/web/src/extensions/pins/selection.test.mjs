import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createPinStore, examples } from './store.ts';
import { bindPinSelection } from './selection.ts';
test('delayed registration adopts a town selected before activation without publishing null', async () => {
 let site = null; const listeners = new Set(); const writes = [];
 const context = {
  subscribe(fn) { listeners.add(fn); fn({site}); return () => listeners.delete(fn); },
  select(patch) { writes.push(patch.site); site = patch.site; listeners.forEach(fn => fn({site})); },
 };
 // Simulate asynchronous extension discovery after a real town selection.
 await Promise.resolve(); context.select({site:'st-johns'});
 const store = createPinStore(); const stop = bindPinSelection(context, store, examples);
 assert.equal(site, 'st-johns'); assert.equal(store.snapshot().active.id, site);
 assert.deepEqual(writes, ['st-johns']);
 context.select({site:'whitbourne'}); assert.equal(store.snapshot().active.id, site);
 assert.deepEqual(writes, ['st-johns','whitbourne']);
 context.select({site:null}); assert.equal(store.snapshot().active,null);
 assert.equal(store.snapshot().pins.length,2);
 store.select('st-johns'); assert.equal(site,'st-johns');
 stop(); assert.equal(listeners.size,0);
});
test('unsupported preselection is preserved without inheriting a fixture town', () => {
 const store = createPinStore(); let writes = 0;
 const stop = bindPinSelection({subscribe(fn) {fn({site:'external-point'}); return () => {};}, select() {writes++;}},store,examples);
 assert.equal(writes,0); assert.equal(store.snapshot().active,null); stop();
});
