import assert from 'node:assert/strict';
import {validCenter,correctionEligible,requestedIndex,selectScan,takeScan} from '../../../../web/src/extensions/m4-source-07/model.ts';
const center={value:241,dqf:0,lat_lon:[47,-52]};
const p={field:'CMI',site:{...center},grid_5x5:[[],[],[null,null,{...center}]],metadata:{time_coverage_start:'one'}};
const c={shifts:[{height_m:0,cloud_subpoint:[47,-52]}]};
assert(validCenter(p));assert(correctionEligible(p,c));
assert(!correctionEligible({...p,field:'HT'},c));
assert(!correctionEligible(p,{shifts:[{height_m:0,cloud_subpoint:[47.01,-52]}]}));
for(const target of [p.site,p.grid_5x5[2][2]]){target.dqf=null;assert(!validCenter(p));assert(!correctionEligible(p,c));target.dqf=0;}
assert.throws(()=>requestedIndex([p],{utc:'missing',field:'CMI'}));
assert.equal(requestedIndex([p],{utc:'one',field:'CMI'}),0);
selectScan('missing','CMI');assert(takeScan());assert.equal(takeScan(),undefined);
console.log('PASS center identity, both quality gates, HT exclusion and missing scan');
