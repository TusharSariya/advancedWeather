import {test} from 'node:test';
import assert from 'node:assert/strict';
import {decodeRaster,frameForUTC,cellForCoordinate,sampleRaster,validatePoint} from './client.ts';
import {createHash} from 'node:crypto';
test('grid, clock, zero and independent validity',async()=>{
 const body=new ArrayBuffer(327680); new Uint8Array(body,262144).fill(1);
 const meta={version:2,simulated:true,field:'wind_east',unit:'m/s',range:[-50,50],grid:{crs:'EPSG:3857',bounds_crs:'EPSG:4326',width:256,height:256,bounds:[-60.5,46.25,-52,51.85],order:'row-major-northwest'},encoding:'float32-le+uint8-validity',byte_count:327680,sha256:createHash('sha256').update(new Uint8Array(body)).digest('hex')};
 const raster=await decodeRaster(meta,body); assert.equal(sampleRaster(raster,234,198),0);
 assert.equal(frameForUTC('2027-01-10T01:30:00Z'),6); assert.throws(()=>frameForUTC('2027-01-10T01:31:00Z'));
 assert.equal(cellForCoordinate(-52,48),null); assert.deepEqual(cellForCoordinate(-60.5,51.85),[0,0]);
 for(const bad of [{...meta,unit:'knots'},{...meta,range:[0,100]},{...meta,grid:{...meta.grid,order:'column-major'}},{...meta,sha256:'bad'}]) await assert.rejects(()=>decodeRaster(bad,body));
 new Uint8Array(body)[0]=1; await assert.rejects(()=>decodeRaster(meta,body));
 assert.throws(()=>validatePoint({version:2,simulated:true,frame:6,valid_utc:'bad'}));
});
