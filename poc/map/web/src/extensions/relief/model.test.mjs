import assert from 'node:assert/strict';
import { test } from 'node:test';
import { readFile } from 'node:fs/promises';
import { stripTypeScriptTypes } from 'node:module';
import { defaultRay, solveSection } from '../section/model.ts';
const source = (await readFile(new URL('./model.ts',import.meta.url),'utf8')).replace('../section/model',new URL('../section/model.ts',import.meta.url).href);
const js = stripTypeScriptTypes(source);
const {reliefGrid,mesh,project,sampleRay}=await import('data:text/javascript;base64,'+Buffer.from(js).toString('base64'));
test('true geometry projection changes visuals but not shared solver angles',()=>{
 const grid=reliefGrid();const ray={...defaultRay,bearingDeg:90};
 const a=solveSection(grid,ray);assert.equal(a.status,'computed');assert.ok(Math.abs(a.highest.angleDeg-5.710593)<.00001);
 assert.notDeepEqual(project([100,0,11],35,35,1),project([100,0,11],90,35,3));assert.deepEqual(solveSection(grid,ray),a);
});
test('missing strip removes every touching face and preserves unknown prefixes',()=>{
 const grid=reliefGrid(true);assert.ok(mesh(grid).length<mesh(reliefGrid()).length);
 for(const face of mesh(grid))assert.ok(!face.some(([x,y])=>x===50||y===50));
 assert.equal(solveSection(grid,defaultRay).status,'unknown');const samples=sampleRay(grid,defaultRay);assert.equal(samples[3].elevationM,0);assert.equal(samples[4].elevationM,null);assert.equal(samples.at(-1).elevationM,null);
 assert.deepEqual(sampleRay(grid,{...defaultRay,rangeM:0}),[]);
});
