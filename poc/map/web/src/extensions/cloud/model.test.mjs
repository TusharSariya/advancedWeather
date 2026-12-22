import {test} from 'node:test';
import assert from 'node:assert/strict';
import {fieldStyle,formatValue} from './model.ts';
import {rasterPixels} from './raster.ts';
import {sampleRaster,frameForUTC} from '../fields/client.ts';
test('independent missing cells, categorical patterns and raw visibility',()=>{
 const raster={values:new Float32Array(65536).fill(1),validity:new Uint8Array(65536).fill(1)};
 raster.validity[0]=0;
 assert.equal(sampleRaster(raster,0,0),null);assert.equal(sampleRaster(raster,1,0),1);
 assert.equal(sampleRaster(raster,256,0),null);
 assert.equal(formatValue('fog',null),'Unknown');assert.equal(formatValue('visibility',1),'1 km');
 const style=fieldStyle('fog'),pixels=rasterPixels(raster,style);
 assert.deepEqual([...pixels.slice(0,4)],style.color(null,0,0));
 assert.notDeepEqual(style.color(1,0,0),style.color(1,1,0));
 assert.equal(frameForUTC('2027-01-10T01:30:00Z'),6);assert.throws(()=>frameForUTC('bad'));
});
