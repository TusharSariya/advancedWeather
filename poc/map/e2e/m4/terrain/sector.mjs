import assert from 'node:assert/strict';
import {destination,sector} from '../../../web/src/extensions/m4-terrain/sector.ts';
for(const [lat,lon] of [[47.56,-52.71],[47.42,-53.55]]){
 const north=destination(lat,lon,0);assert(Math.abs(north[0]-lon)<1e-10);assert(Math.abs(north[1]-lat-10000/6371008.8*180/Math.PI)<1e-10);
 assert.deepEqual(sector(lat,lon,360),sector(lat,lon,0));
 const east=destination(lat,lon,90);assert(east[0]>lon);
 const p=lat*Math.PI/180,q=east[1]*Math.PI/180,d=(east[0]-lon)*Math.PI/180;
 const distance=6371008.8*2*Math.asin(Math.sqrt(Math.sin((q-p)/2)**2+Math.cos(p)*Math.cos(q)*Math.sin(d/2)**2));
 assert(Math.abs(distance-10000)<1e-6);
 assert.equal(sector(lat,lon,359).right,0);
}
assert.throws(()=>destination(NaN,0,0));
console.log('PASS cardinal direction, independent distance, north wrap and invalid coordinate');
