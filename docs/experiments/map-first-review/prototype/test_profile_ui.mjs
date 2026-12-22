import test from 'node:test';
import assert from 'node:assert/strict';
import vm from 'node:vm';
import {readFileSync} from 'node:fs';
const code=readFileSync(new URL('profile_ui.js',import.meta.url),'utf8').split('function loadProfiles')[0];
function context(){
 const c=vm.createContext({model:()=> 'wn',field:k=>k,instants:['2026-12-23T01:00:00Z'],site:0,Date,Number,Map});
 vm.runInContext(code,c);
 return c;
}
test('time identity, expiry and dry precipitation stay distinct',()=>{
 const c=context();
 vm.runInContext("profileRows.set('wn/precipitation',{expires:Date.now()/1000+60,frames:[{valid:instants[0],values:[0,null]}]})",c);
 assert.equal(c.profileValue('precipitation',0),0);
 vm.runInContext("site=1",c);assert.equal(c.profileValue('precipitation',0),null);
 vm.runInContext("site=0;profileRows.get('wn/precipitation').frames[0].valid='2026-12-23T02:00:00Z'",c);assert.equal(c.profileValue('precipitation',0),null);
 vm.runInContext("profileRows.get('wn/precipitation').expires=0",c);assert.equal(c.profileData('precipitation'),null);
});
test('temperature converts once and scale expands for actual extremes',()=>{
 const c=context();
 vm.runInContext("profileRows.set('wn/temperature',{expires:Date.now()/1000+60,frames:[{valid:instants[0],values:[300,270]}]})",c);
 assert.ok(Math.abs(c.profileValue('temperature',0)-26.85)<1e-9);
 assert.ok(Math.abs(c.profileScale('temperature')[1]-26.85)<1e-9);
});

test('interaction refresh coalesces expired profiles and completion cannot retry itself',async()=>{
 let requests=0,resolve,redraw=[];
 const source=readFileSync(new URL('profile_ui.js',import.meta.url),'utf8').split('function drawProfiles')[0];
 const c=vm.createContext({model:()=> 'wn',field:k=>k,enabled:()=>['wind'],instants:['2026-12-23T01:00:00Z'],site:0,Date,Number,Map,
  fetch:()=>{requests++;return new Promise(r=>{resolve=r})},drawProfiles:refresh=>redraw.push(refresh)});
 vm.runInContext(source,c);
 vm.runInContext("profileRows.set('wn/wind',{expires:0});loadProfiles();loadProfiles()",c);
 assert.equal(requests,1);assert.equal(c.profileStatus('wind'),'Loading…');
 resolve({ok:true,json:async()=>({model:'wn',field:'wind',expires:Date.now()/1000+60,frames:[{valid:'2026-12-23T01:00:00Z',values:[4,5]}]})});
 await vm.runInContext("profilePending.get('wn/wind')",c);
 assert.equal(c.profileValue('wind',0),4);assert.deepEqual(redraw,[false]);
 vm.runInContext("profileRows.get('wn/wind').expires=0;loadProfiles()",c);
 assert.equal(requests,2);
 resolve({ok:true,json:async()=>({model:'wn',field:'wind',expires:0,frames:[]})});
 await vm.runInContext("profilePending.get('wn/wind')",c);
 assert.match(c.profileStatus('wind'),/Load failed/);assert.equal(requests,2);assert.deepEqual(redraw,[false,false]);
 vm.runInContext('loadProfiles()',c);assert.equal(requests,3);assert.equal(c.profileStatus('wind'),'Loading…');
 resolve({ok:false});await vm.runInContext("profilePending.get('wn/wind')",c);
 assert.match(c.profileStatus('wind'),/Load failed/);assert.equal(requests,3);
});
