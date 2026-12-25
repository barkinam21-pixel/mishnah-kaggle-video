'use strict'
const {test} = require('node:test')
const assert = require('node:assert/strict')
const {choose, targets} = require('./planner.js')

test('choice defaults safe and respects exact positive and negative preferences', () => {
  assert.equal(choose(['Yes','No'],{}), null)
  assert.equal(choose(['Yes','No'],{prefer:['no']}), 1)
  assert.equal(choose(['Yes','No'],{prefer:['yes'], avoid:['YES']}), null)
  assert.equal(choose(['Yes','No'],{prefer:['y']}), null)
  assert.equal(choose(['Accept','Accept'],{prefer:['Accept']}), null)
  assert.equal(choose(['Buy'],{prefer:['buy']}), null)
  assert.equal(choose(['למחוק'],{prefer:['למחוק']}), null)
  assert.equal(choose(['עזרה','סירוב'],{prefer:['עזרה']}), 0)
})
const event = (id,code,dest) => ({id,x:id,y:id,trigger:dest?1:0,commands:2,codes:[code],
    pageIndex:0,distance:id,destination:dest?{map_id:dest}:null})
test('prefer live quest and item interactions, left-behind destinations last, no hazards', () => {
  const events = [event(1,201,1),event(2,201,3),event(3,101),event(4,126),event(5,302),
    {...event(6,126),hazard:true},{...event(7,126),commands:0}]
  const memory = {from:1,visits:{},maps:{1:1,2:1}}
  assert.deepEqual(targets(2,events,memory).map(x=>x.id),[4,3,2,1])
  const first=targets(2,events,memory)[0]
  memory.visits[first.key] = 1
  assert.deepEqual(targets(2,events,memory).map(x=>x.id),[3,2,1])
  events[3].pageIndex = 1
  assert.equal(targets(2,events,memory)[0].id,4)
})
test('a door loop or a failed interaction has a bounded retry count', () => {
  const events = [event(1,201,2),event(2,101)]
  const m={visits:{},maps:{}}
  for (const a of targets(1,events,m)) m.visits[a.key] = 2
  assert.deepEqual(targets(1,events,m),[])
})
test('dynamic counters require a unique requested stat and exclusions win',()=>{
 assert.equal(choose(['Agility -> 3','Strength -> 7'],{prefer:['agility']}),0)
 assert.equal(choose(['Agility -> 3','Strength -> 7'],{prefer:['agility'],avoid:['Agility -> 3']}),null)
 assert.equal(choose(['Agility -> 3','Agility -> 7'],{prefer:['agility']}),null)
 assert.equal(choose(['Buy -> 3'],{prefer:['Buy']}),null)
})
test('seek a known newly unlocked turn-in through previously used exits',()=>{
 const memory={maps:{1:1,2:2,3:1},visits:{},graph:{1:[2],2:[3]}}
 const routes=[event(11,201,2),event(12,201,4)]
 assert.equal(targets(1,routes,memory,new Set([3]))[0].id,11)
})
test('skip locked exits and return after acquisition, with no event id assumptions',()=>{
  const {analyze,passed}=require('./planner.js')
  const p={map:40,maps:{},visits:{}}, state={flags:{7:true},self:{},items:{},vars:{4:2}}
  const empty={conditions:{},list:[{code:0}]}
  const give={conditions:{itemValid:true,itemId:2,switch1Valid:true,switch1Id:7},trigger:0,list:[{code:121,parameters:[5,5,0]}]}
  analyze(40,[{event:{...event(9,201,50),destination:{active:false,map_id:50}},index:0,pages:[empty,give]}],state,p)
  assert.deepEqual(p.graph[40],[])
  assert.equal(analyze(51,[],state,p).goalMaps.size,0)
  state.items[2]=1
  assert.deepEqual([...analyze(51,[],state,p).goalMaps],[40])
  assert.ok(passed(['var',4,1,2],state))
  assert.equal(choose(['Comprar'],{prefer:['Comprar']}),null)
})
test('changing playtime does not reopen a door, crossing a quest threshold does',()=>{
  const {progressed}=require('./planner.js')
  const tasks={'4/1':{map:4,pending:[[['var',3,1,5]]]}}
  const state=(timer,count)=>({items:{},flags:{},self:{},vars:{2:timer,3:count}})
  assert.equal(progressed(state(3,3),state(8,4),tasks),false)
  assert.equal(progressed(state(8,4),state(9,5),tasks),true)
  assert.equal(progressed(state(8,5),state(9,6),tasks),false)
  assert.equal(progressed(state(4,3),{...state(5,3),items:{8:1}},tasks),true)
})
