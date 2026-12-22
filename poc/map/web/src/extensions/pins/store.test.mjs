import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createPinStore, examples } from './store.ts';
test('unique stable session identity, removal, unknown and reset', () => {
 const store = createPinStore(); examples.forEach(p => store.add(p.coordinates));
 store.add(examples[1].coordinates); assert.equal(store.snapshot().pins.length, 3);
 store.remove('whitbourne'); assert.equal(store.snapshot().active.id, 'unsupported');
 assert.equal(store.snapshot().active.coverage, 'outside');
 const id = store.add([1, 2]); store.remove(id); assert.equal(store.add([1,2]), id);
 assert.equal(store.select('missing'), false);
 assert.throws(() => store.add([NaN, 0])); assert.throws(() => store.add([0, 91]));
 assert.throws(() => { store.snapshot().pins.push(examples[0]); });
 store.clear(); assert.deepEqual(store.snapshot(), { pins: [], active: null });
 assert.equal(createPinStore().snapshot().pins.length, 0);
});
test('unsubscribe releases observers', () => {
 const store = createPinStore(); let n = 0; const stop = store.subscribe(() => n++);
 stop(); store.add([0,0]); assert.equal(n, 1);
});

test('unchanged selections preserve subscribers and clearing releases coordinate identities', () => {
 const store = createPinStore(); const id = store.add([1, 2]);
 let updates = 0; store.subscribe(() => updates++);
 store.select(id); store.add([1, 2]); assert.equal(updates, 1);
 store.select(null); assert.equal(store.snapshot().active, null);
 assert.equal(store.snapshot().pins.length, 1);
 store.select(null); assert.equal(updates, 2);
 assert.match(store.snapshot().pins[0].name, new RegExp(id));
 store.clear(); assert.notEqual(store.add([1, 2]), id);
});
