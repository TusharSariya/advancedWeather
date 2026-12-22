import assert from 'node:assert/strict';
import { test } from 'node:test';
import { ridgeGrid, defaultRay, solveSection, createRaySelection } from './model.ts';
test('analytic ridge and independent instrument height', () => {
  for (const [height, angle] of [[1, 5.710593], [3, 4.573921]]) {
    const result = solveSection(ridgeGrid, { ...defaultRay, instrumentHeightM: height });
    assert.equal(result.status, 'computed'); assert.equal(result.highest.distanceM, 100);
    assert.ok(Math.abs(result.highest.angleDeg - angle) < 0.00001);
  }
});
test('missing cells, zero range, datums and invalid values invalidate result', () => {
  const missing = structuredClone(ridgeGrid); missing.rows[20][10] = null;
  for (const [grid, patch] of [[missing, {}], [ridgeGrid, { rangeM: 0 }], [ridgeGrid, { datum: 'ellipsoid' }], [ridgeGrid, { instrumentHeightM: NaN }], [ridgeGrid, { bearingDeg: 180 }]]) assert.equal(solveSection(grid, { ...defaultRay, ...patch }).status, 'unknown');
});
test('shared selection snapshots and unsubscribe', () => {
  const state = createRaySelection(); let calls = 0;
  const stop = state.subscribe(() => calls++); state.set({ instrumentHeightM: 3 });
  const copy = state.get(); copy.rangeM = 0; assert.equal(state.get().rangeM, 150);
  stop(); state.set({ instrumentHeightM: 1 }); assert.equal(calls, 2);
});
