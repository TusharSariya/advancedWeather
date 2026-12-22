import { test } from 'node:test';
import assert from 'node:assert/strict';
import { project, trajectory } from './geometry.ts';
test('analytic north east zenith and seam', () => {
 assert.deepEqual(project(0,0),{x:170,y:30});
 assert.deepEqual(project(90,0),{x:310,y:170});
 assert.deepEqual(project(71,90),{x:170,y:170});
 const a=project(359,0), b=project(1,0);
 assert.ok(Math.abs(a.y-b.y)<1e-10); assert.ok(Math.abs(a.x-b.x)<5);
 assert.equal(project(12,-1),null); assert.throws(()=>project(NaN,1));
});
test('missing and cadence gaps start separate segments',()=>{
 const r=(minute, altitudeDeg=30)=>({validUTC:`2027-01-10T00:${minute}:00Z`,azimuthDeg:1,altitudeDeg});
 assert.equal((trajectory([r('00'),null,r('30')]).match(/M/g)||[]).length,2);
 assert.equal((trajectory([r('00'),r('30')]).match(/L/g)||[]).length,1);
 assert.equal(trajectory([null,r('00',-4)]).trim(),'');
});
