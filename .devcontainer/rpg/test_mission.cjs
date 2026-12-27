const {test}=require('node:test'),assert=require('node:assert/strict')
const {missionLedger,observeOutcome,selectTask,verifyLeg,objectiveEvidence,taskClock}=require('./mission.js')
const {targets,analyze}=require('./planner.js')
const observation=(over={})=>({map:7,x:2,y:3,proof:{},items:{},clock:'morning',...over})
const step={id:15,key:'7/15/0',map:7,mission:'a',stage:'Q'}
test('separate physical progress, new quest milestones, no-op and recycled story values',()=>{
 const m={}
 const l=missionLedger(m)
 const s=observation({proof:{'v3':2}})
 assert.equal(observeOutcome(l,s).gains.length,0)
 l.pending={...step,to:8}
 assert.equal(observeOutcome(l,observation({...s,map:9})).effect,'redirect')
 assert.equal(l.milestones,0)
 l.pending=step
 assert.equal(observeOutcome(l,s).effect,'unchanged')
 l.pending=step
 assert.deepEqual(observeOutcome(l,observation({proof:{v3:3}})).gains,['v3'])
 assert.equal(observeOutcome(l,s).gains.length,0)
 const saved=JSON.parse(JSON.stringify(m))
 assert.equal(observeOutcome(missionLedger(saved),observation({proof:{v3:3}})).gains.length,0)
 assert.equal(missionLedger(saved).milestones,1)
})
test('an exhausted goal rotates across reload and a changed prerequisite enables retry',()=>{
 const m={},l=missionLedger(m),rows=[{key:'a',goals:[9]},{key:'b',goals:[10]}]
 assert.equal(selectTask(l,rows,7,'Q').key,'a')
 for(let i=0;i<2;i++){l.pending=step;observeOutcome(l,observation())}
 const saved=missionLedger(JSON.parse(JSON.stringify(m)))
 assert.equal(selectTask(saved,rows,7,'Q').key,'b')
 assert.equal(selectTask(saved,rows,7,'R').key,'a')
})
test('break a two-tile movement oscillation even without an identical adjacent command',()=>{
 const l=missionLedger({})
 let blocked=false
 for (const x of [2,3,2,3,2]) blocked=verifyLeg(l,step,observation({x}))||blocked
 assert.ok(blocked)
 assert.equal(verifyLeg(l,{...step,id:16},observation()),false)
})
test('clock, cosmetic switches and notes do not count as quest completions',()=>{
 const state={flags:{2:true,3:true},vars:{1:3,2:1,3:12}}
 const d={variables:['','Main Story Prog','Time of Day','Steps'],switches:['','Night','Phone Collected','Lamp']}
 const sys={_questsObjectivesCompleted:{1:['2']}}
 assert.deepEqual(objectiveEvidence(state,d,sys),{v1:3,s2:1,'q1.2':1})
 assert.equal(taskClock('Meet at the park in the afternoon','Morning'),'later')
 assert.equal(taskClock('Meet at the park in the afternoon','Afternoon'),'now')
})
test('avoid an unproductive door even if the shortest route still points through it',()=>{
 const focus={goals:[4],stage:'A',blocked:new Set([1])},m={maps:{},visits:{},graph:{2:[4],3:[4]}}
 const data=[2,3].map((n,i)=>({event:{id:i+1,commands:1,trigger:1,distance:i,destination:{map_id:n}},pages:[{trigger:1,conditions:{},list:[{code:201,parameters:[0,n]}]}],index:0}))
 const p=analyze(1,data,{flags:{},items:{},vars:{},self:{}},m,[],[],focus)
 assert.equal(targets(1,p.events,m,p.goalMaps)[0].id,2)
})
test('a future meeting becomes a clock subtask, a phone location resolves the NPC before route alternatives',()=>{
 const {agenda}=require('./mission.js')
 const infos=[null,{name:'Home'},{name:'School Outside'},{name:'Mira'}]
 const destinations=[{title:'School',id:2}]
 const a=agenda(['Meet Mira in the afternoon'],new Map([['Meet Mira in the afternoon','School']]),infos,destinations,'Morning')
 assert.deepEqual(a.later[0].goals,[2])
 assert.equal(a.now.length,0)
 const b=agenda(['Go to School','Back at Home'],new Map(),infos,destinations,'Morning')
 assert.deepEqual(b.now.map(x=>x.goals),[[2],[1]])
})
test('an actual phone unlock counts once, clock resets and time indicators do not',()=>{
 const data={switches:['','Mira Phone Number','Phone Hidden','Morning'],variables:[]}
 assert.deepEqual(objectiveEvidence({flags:{1:true,2:true,3:true},vars:{}},data,{}),{s1:1})
})
test('unproductive world-map access gives another location a chance only after a valid rotation',()=>{
 const {excludedEvents}=require('./mission.js')
 const l=missionLedger({})
 const t={...step,to:11}
 l.pending=t
 observeOutcome(l,observation({map:11}))
 l.pending=t
 observeOutcome(l,observation({map:11}))
 assert.ok(excludedEvents(l,7,'Q','a').has(t.id))
 assert.ok(!excludedEvents(l,7,'Q','b').has(t.id))
})
test('routine class and time labels work without approving spending or unclear outcomes',()=>{
 const {decide}=require('./decisions.js')
 for(const name of ['Attend class','Go to class','Pass the time','Head to school','Enter the building'])
  assert.equal(decide([name,'Cancel'],{},'',[[],[]]).index,0,name)
 assert.equal(decide(['Attend class','Cancel'],{},'',[[{code:125,parameters:[1,0,1]}],[]]).index,null)
 assert.equal(decide(['Pass the time','Cancel'],{avoid:['@wait']},'',[[],[]]).index,null)
})
