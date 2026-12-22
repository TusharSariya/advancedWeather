import assert from 'node:assert/strict';
import {qualified} from '../../../../web/src/extensions/m4-source-31/record.ts';
// Synthetic contract data tests rejection and masking only; never provider evidence.
const cell={elevationM:42,mask:'valid',row:0,col:0,bounds:[-53.6,47.4,-53.59,47.41],nativeBounds:[0,0,30,30]};
const record={site:'whitbourne',bearing:0,source:'Synthetic contract check',edition:null,receipt:'2026-12-22T00:00:00Z',expires:Date.now()/1000+60,digest:'synthetic',attribution:'synthetic',limitations:'not provider data',resolutionMetres:30,crs:'synthetic',datum:'synthetic',units:'m',coverage:cell.bounds,center:cell,ray:[{...cell,distanceM:0},{...cell,elevationM:null,mask:'void',distanceM:30}],sourceRequests:0};
assert.equal(qualified(record,'whitbourne',360).ray[1].elevationM,null);
const outside=structuredClone(record);outside.ray[1]={elevationM:null,mask:'outside',row:null,col:null,bounds:null,distanceM:30};assert.equal(qualified(outside,'whitbourne',0).ray[1].bounds,null);
for(const mutation of [r=>r.expires=0,r=>r.units='ft',r=>r.center.elevationM=null,r=>r.ray[1].elevationM=0,r=>r.center.bounds=[0,0,0,0],r=>r.site='st-johns',r=>r.bearing=1,r=>r.resolutionMetres=10,r=>r.datum='',r=>r.ray[1].distanceM=-1,r=>r.sourceRequests=1]){
 const bad=structuredClone(record);mutation(bad);assert.throws(()=>qualified(bad,'whitbourne',0));
}
console.log('PASS synthetic stale, units, mask/null, bounds, selection, resolution, datum, distance and provider-call rejection');
