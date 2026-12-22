import { test } from 'node:test';
import assert from 'node:assert/strict';
import { twilight, horizon, lightAt, lightSummary } from './model.ts';
test('exact boundaries and unknowns', () => {
  assert.deepEqual([0,-6,-9,-12,-18,-19,null,NaN].map(twilight), ['Day','Civil twilight','Nautical twilight','Nautical twilight','Astronomical twilight','Astronomical night',null,null]);
  assert.deepEqual([-1,0,1,null].map(horizon), ['Below horizon','On horizon','Above horizon','Unknown']);
});
test('UTC cadence, site isolation and missing evidence', () => {
  const row = lightAt('st-johns','2027-01-10T00:00:00Z');
  assert.match(lightSummary(row), /75% illuminated · Below horizon/);
  assert.match(lightSummary({...row,lunarAltitudeDeg:null}), /75% illuminated · Unknown/);
  assert.match(lightSummary({...row,solarAltitudeDeg:null}), /twilight unknown/);
  assert.equal(lightAt('st-johns','2027-01-10T00:15:00Z'),null);
  assert.equal(lightAt('other','2027-01-10T00:00:00Z'),null);
  assert.equal(twilight(lightAt('whitbourne','2027-01-10T01:30:00Z').solarAltitudeDeg),'Astronomical night');
});
