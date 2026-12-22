import { test } from 'node:test';
import assert from 'node:assert/strict';
import { LatestRequest, validateEnvelope } from './api.ts';
const selection = {scene:'synthetic',scenario:'demo',source:'a',site:null,target:null,cutoff:'2027-01-10T00:00:00Z',validUTC:null,frameStatus:'loading',generation:1};
test('two synthetic adapters: late result and late error cannot commit',async()=>{
 const request=new LatestRequest();let resolve;let committed=[];
 const slow={id:'slow',load:()=>new Promise(r=>resolve=r)};
 const fast={id:'fast',load:async s=>({version:1,selection:s,data:'fast'})};
 const pending=request.load(slow,selection,x=>committed.push(x));
 await request.load(fast,{...selection,source:'b'},x=>committed.push(x));
 resolve({version:1,selection,data:'slow'});assert.equal(await pending,false);assert.deepEqual(committed,['fast']);
 let reject;const failing=request.load({id:'fail',load:()=>new Promise((_,r)=>reject=r)},selection,()=>assert.fail());
 request.dispose();reject(Error('late'));assert.equal(await failing,false);
});
test('reject version, scene and valid time mismatch',()=>{
 for(const value of [{version:2,selection},{version:1,selection:{...selection,scene:'other'}},{version:1,selection:{...selection,validUTC:'bad'}}]) assert.throws(()=>validateEnvelope(value,selection));
});
