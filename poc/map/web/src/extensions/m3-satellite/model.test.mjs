import {test} from 'node:test';
import assert from 'node:assert/strict';
import {scans,cutoff,selectScan,local} from './model.ts';
test('22:00 local excludes delayed receipt and has own date',()=>{assert.equal(selectScan(cutoff).scan.id,'earlier');assert.match(local(cutoff),/10:00|22:00/);assert.equal(selectScan(cutoff).age,10)});
test('delayed scan appears only after complete receipt',()=>{assert.equal(selectScan('2026-12-23T01:32:00Z').scan.id,'earlier');assert.equal(selectScan('2026-12-23T01:33:00Z').scan.id,'delayed')});
test('missing and expired data clear scan',()=>{assert.equal(selectScan(cutoff,scans.slice(1)).scan,null);assert.equal(selectScan('2026-12-23T01:51:00Z').scan,null)});
