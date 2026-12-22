import { test } from 'node:test';
import assert from 'node:assert/strict';
import { advance, vector } from './model.ts';
test('movement is toward east/north, calm remains zero, missing stays unknown', () => {
  assert.equal(vector(4,0).movement,'Moving east (90° toward)');
  assert.equal(vector(0,4).movement,'Moving north (0° toward)');
  assert.equal(vector(0,0).speed,0);
  assert.equal(vector(null,4),null); assert.equal(vector(4,null),null);
  assert.equal(vector(NaN,4),null);
  assert.ok(advance(-53,48,4,0,1)[0] > -53);
  assert.ok(advance(-53,48,0,4,1)[1] > 48);
  assert.deepEqual(advance(-53,48,4,0,1),advance(-53,48,4,0,1));
});
