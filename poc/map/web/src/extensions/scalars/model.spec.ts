import {test,expect} from '@playwright/test';
const assert = {equal: (a:unknown,b:unknown)=>expect(a).toBe(b),deepEqual:(a:unknown,b:unknown)=>expect(a).toEqual(b),throws:(f:()=>unknown)=>expect(f).toThrow(),ok:(a:unknown)=>expect(a).toBeTruthy()};
import {fieldStyle,formatValue,scalarDescriptors} from './model';
import {specs} from '../fields/client';
import {rasterPixels} from '../cloud/raster';
test('probe labels, independent unknown and invalid humidity',()=>{
 for(const [f,v,label] of [['temperature',-2,'-2 °C'],['dew_point',-4,'-4 °C'],['precipitation',0,'0 mm/h'],['seeing',1.5,'1.5 arcsec'],['smoke',0,'Absent'],['aerosol_optical_depth',null,'Unknown']]) assert.equal(formatValue(f as keyof typeof specs,v as number | null),label);
 assert.throws(()=>formatValue('relative_humidity',101));
 assert.equal(formatValue('transparency',1),'1 synthetic index');
});
test('stable endpoint bins and point/raster parity for every map',()=>{
 for(const [field] of scalarDescriptors){
 const style=fieldStyle(field),[,lo,hi]=specs[field];
 assert.deepEqual(style.color(lo,0,0),[30,65,90,210]);
 assert.deepEqual(style.color(hi,0,0),[200,220,235,210]);
 const raster={values:new Float32Array(65536).fill(lo),validity:new Uint8Array(65536).fill(1)};
 assert.deepEqual([...rasterPixels(raster as Parameters<typeof rasterPixels>[0],style).slice(0,4)],style.color(lo,0,0));
 assert.ok(style.legend.includes('Unknown'));
 }
});
