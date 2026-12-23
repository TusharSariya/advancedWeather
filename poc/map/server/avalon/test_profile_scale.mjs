import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';
import vm from 'node:vm';

const source = readFileSync(new URL('./profile_ui.js', import.meta.url), 'utf8');
test('profile scale uses outward integer bounds without rounding samples', () => {
  const context = vm.createContext({ addEventListener() {} });
  vm.runInContext(source, context);
  const result = vm.runInContext(`
    const instants=['2026-12-23T00:00:00Z','2026-12-23T01:00:00Z'];
    const site=0, model=()=> 'hr', field=k=>k;
    const samples=[262.222,284.555];
    profileRows.set('hr/temperature',{
      expires:Date.now()/1000+3600,
      frames:instants.map((valid,i)=>({valid,values:[samples[i]]}))
    });
    JSON.stringify({scale:profileScale('temperature'),
      values:instants.map((_,i)=>profileValue('temperature',i)),
      original:profileRows.get('hr/temperature').frames.map(f=>f.values[0]),
      missingScale:profileScale('wind')});
  `, context);
  const { scale, values, original, missingScale } = JSON.parse(result);
  assert.deepEqual(scale, [-11, 12]);
  assert.deepEqual(original, [262.222, 284.555]);
  assert.deepEqual(values, original.map(value => value - 273.15));
  assert.ok(values.every(value => value >= scale[0] && value <= scale[1]));
  assert.deepEqual(missingScale, [0, 20]);
});
