import {stripTypeScriptTypes} from 'node:module';
import {readFile, writeFile, mkdtemp, rm} from 'node:fs/promises';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import assert from 'node:assert/strict';
const temp = await mkdtemp(join(tmpdir(),'faults-'));
try {
 for (const [input,output] of [['../api.ts','api.mjs'],['transport.ts','transport.mjs']]) {
  const source = await readFile(new URL(input,import.meta.url),'utf8');
  await writeFile(join(temp,output),stripTypeScriptTypes(source,{mode:'strip'}).replaceAll("'../api'","'./api.mjs'"));
 }
 const {decision,FaultSession} = await import(join(temp,'transport.mjs'));
 const original = decision('2027-01-10T00:00:00Z');
 assert.equal(original.selected,'earlier');
 assert.equal(decision('2027-01-10T00:15:00Z').selected,'replacement');
 assert.equal(original.selected,'earlier'); assert.ok(Object.isFrozen(original));
 assert.match(original.excluded[0].reason,/receipt/);
 const selection = {scene:'grid',scenario:'A',source:'v2',site:null,target:null,cutoff:original.cutoff,validUTC:'2027-01-10T01:30:00Z',frameStatus:'ready',generation:1};
 let pixels = null, calls = 0;
 const session = new FaultSession({id:'local',async load(s){calls++; return {version:1,selection:{...s},data:s.generation};}},()=>pixels=null,data=>pixels=data);
 await session.request(selection); assert.equal(pixels,1);
 for (const preset of ['timeout','missing','expired']) {
  session.transport.preset=preset; await session.request(selection); assert.equal(pixels,null); assert.match(session.trace.at(-1).result,new RegExp(preset));
 }
 assert.equal(calls,1);
 session.transport.preset='out-of-order';
 const old = session.request(selection); await Promise.resolve(); await Promise.resolve();
 session.transport.preset='recovery'; await session.request({...selection,generation:2,validUTC:'2027-01-10T01:45:00Z'});
 assert.equal(pixels,2); session.transport.flush(); await old; assert.equal(pixels,2);
 assert.match(session.trace.at(-1).result,/obsolete/);
 session.reset(); assert.equal(pixels,null); assert.equal(session.displayed,null); assert.equal(session.trace.length,0);
 session.transport.preset='out-of-order';
 const resetPending=session.request(selection); await Promise.resolve(); await Promise.resolve();
 session.reset(); await resetPending; assert.equal(session.trace.length,0); assert.equal(pixels,null);
 const invalid = new FaultSession({id:'bad',async load(s){return {version:1,selection:{...s,scenario:'B'},data:3};}},()=>pixels=null,data=>pixels=data);
 await invalid.request(selection); assert.equal(pixels,null); assert.match(invalid.trace[0].result,/mismatched/);
 console.log('PASS: immutable decisions, receipt exclusion, timeout/missing/expired, seek-before-retry, out-of-order recovery, reset, normal validation; zero network calls');
} finally {await rm(temp,{recursive:true,force:true});}
