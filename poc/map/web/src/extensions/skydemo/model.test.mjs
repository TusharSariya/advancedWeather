import { test } from 'node:test';
import assert from 'node:assert/strict';
import { eventState, skySelection, illustrativeWindow } from './model.ts';
test('events preserve absence and coverage; never infer transit from maximum', () => {
  assert.equal(eventState(null), 'Unavailable');
  assert.equal(eventState('invalid'), 'Unavailable');
  assert.equal(eventState('2027-01-10T05:30:00Z'), 'Outside window');
  assert.equal(eventState('2027-01-10T02:30:00Z'), 'Supplied simulated event');
  assert.match(illustrativeWindow(true), /no continuous visibility/);
});
test('downstream handoff preserves UTC and unknown availability', () => {
  const result = skySelection({ site: 'whitbourne', target: 'sirius-demo', validUTC: null, cutoff: '2027-01-10T00:00:00Z' });
  assert.deepEqual(result, { site: 'whitbourne', target: 'sirius-demo', validUTC: null, cutoffUTC: '2027-01-10T00:00:00Z', releaseUTC: null, availableUTC: null });
});
