import { test } from 'node:test';
import assert from 'node:assert/strict';
import {Replay,validatePreset,stateHash,FIELDS,END} from './replay.ts';
import {preset} from './fixtures.ts';
const create = p => new Replay(p,{mode:'test',enabled:true});
test('independent sessions, ordered steps, reset and detached snapshots', () => {
  for (const name of FIELDS) {
    const a=create(preset(name)), b=create(preset(name));
    const initial=stateHash(a.snapshot());
    assert.equal(stateHash(a.step()),stateHash(b.step()));
    assert.equal(stateHash(a.advanceTo(END)),stateHash(b.advanceTo(END)));
    const final=stateHash(a.snapshot());
    assert.equal(stateHash(a.reset()),initial);
    assert.equal(stateHash(a.advanceTo(END)),final);
    const copy=a.snapshot(); copy.applied.length=0;
    assert.equal(a.snapshot().applied.length,2);
  }
});
test('reject invalid complete payload before applying', () => {
  const edits=[p=>p.url='https://invalid.example',p=>p.events[0].value='alert(1)',p=>p.baseScene='m1',p=>p.version=2,
    p=>p.events.push({...p.events[0],id:'duplicate'}),p=>p.events.reverse(),p=>p.events[0].site='elsewhere',p=>p.events[0].expected='unknown'];
  for(const edit of edits){const p=preset('fog');edit(p); assert.throws(()=>validatePreset(p));assert.throws(()=>create(p));}
});
test('late receipt is processed but excluded from historical evidence',()=>{
 const r=create(preset('receipt')); const s=r.advanceTo(END);
 assert.equal(s.applied.length,2);assert.equal(Object.keys(s.state).length,1);
 assert.throws(()=>r.advanceTo('2027-01-10T00:00:00.000Z'));
});
test('opt in and production guard',()=>{
 for(const mode of ['test','development','production']) assert.throws(()=>new Replay(preset('fog'),{mode,enabled:false}));
 assert.throws(()=>new Replay(preset('fog'),{mode:'production',enabled:true}));
});
test('representative fault values and stable identities',()=>{
 assert.deepEqual(preset('delay').events.map(e=>e.value),[0,15]);
 assert.deepEqual(preset('front').events.map(e=>e.value),[0,1]);
 assert.equal(preset('receipt').events[1].available,'2027-01-10T00:10:00.000Z');
 for(const name of FIELDS.filter(n=>n!=='conflict')) {
  const [a,b]=preset(name).events;
  for(const key of ['scenario','member','site','valid']) assert.equal(a[key],b[key]);
 }
 assert.notEqual(preset('conflict').events[0].member,preset('conflict').events[1].member);
 for(const key of ['site','scenario','member']) {
  const p=preset('fog');p.events[0][key]=[p.events[0][key]];assert.throws(()=>validatePreset(p));
 }
 const p=preset('delay');p.mode='weather';assert.throws(()=>validatePreset(p));
 const mixed=preset('fog');mixed.events[1].field='outage';assert.throws(()=>validatePreset(mixed));
});
