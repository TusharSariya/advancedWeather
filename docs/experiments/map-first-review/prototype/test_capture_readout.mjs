import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import vm from 'node:vm';
const html=readFileSync(new URL('./index.html',import.meta.url),'utf8');
const info=html.slice(html.indexOf('function captureInfo'),html.indexOf('const safe='));
const lookup=html.slice(html.indexOf('let captureIndex='),html.indexOf('let captureTrackKey'));
function context(records=[]){const c=vm.createContext({forecastTimeline:{records},model:()=> 'wn',field:k=>k});vm.runInContext(info+lookup,c);return c}
test('latest constituent, missing and unavailable receipts',()=>{const c=context();assert.equal(c.captureInfo({receipt:'2026-12-22T01:00:00Z',parents:[{receipt:'2026-12-22T03:00:00Z'}]}).captured,'2026-12-22T03:00:00Z');assert.equal(c.captureInfo({}).captured,null);assert.equal(c.captureInfo({why:'missing'}),null)});
test('native humidity priority and late metadata revisions',()=>{const base={model:'wn',field:'humidity',initialization:'2026-12-22T00:00:00Z',cachedTimes:['2026-12-23T01:00:00Z']};const c=context([{...base,revision:'extended',receipt:'2026-12-22T22:00:00Z'},{...base,revision:'retained-baseline',receipt:'2026-12-22T18:00:00Z'}]);assert.equal(c.captureRecords('humidity','2026-12-23T01:00:00+00:00')[0].revision,'retained-baseline');assert.equal(c.captureRecords('humidity','2026-12-23T02:00:00Z').length,0);c.forecastTimeline={records:[{...base,revision:'late',receipt:'2026-12-22T23:00:00Z'}]};assert.equal(c.captureRecords('humidity',base.cachedTimes[0])[0].revision,'late')});
