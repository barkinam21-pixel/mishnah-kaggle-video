'use strict'
const {test}=require('node:test')
const assert=require('node:assert/strict')
const {analyze,targets,noteTravel,readMissions,missionRoute,worldIndex}=require('./planner.js')
const {decide}=require('./decisions.js')
const state={flags:{},self:{},items:{},vars:{},actors:[]}
const cmd=(code,...parameters)=>({code,parameters,indent:0})
const portal=(id,destination,extra=[])=>({
 event:{id,trigger:1,commands:1,x:id,y:1,distance:id,destination:{map_id:destination}},
 pages:[{conditions:{},trigger:1,list:[...extra,cmd(201,0,destination)]}],index:0})
const fresh=()=>({maps:{},visits:{}})
function plan(data,m=fresh(),focus={}) {
 const p=analyze(1,data,state,m,[],[],focus)
 return targets(1,p.events,m,p.goalMaps)
}
test('two entrances to a replay room do not compete with a real exit',()=>{
 const doors=[portal(1,4,[cmd(121,3,3,1)]),portal(2,4),portal(3,6)]
 assert.deepEqual(plan(doors,fresh(),{optional:[4]}).map(t=>t.id),[3])
})
test('repeated transfer observed through different events survives a switch reset and reload',()=>{
 const m=fresh()
 noteTravel(m,1,4,'A')
 noteTravel(m,4,1,'A')
 m.edges={}
 const doors=[portal(1,4),portal(2,4),portal(3,6)]
 assert.deepEqual(plan(doors,JSON.parse(JSON.stringify(m)),{stage:'A'}).map(t=>t.id),[3])
 assert.equal(plan(doors,m,{stage:'B',goals:[4]})[0].to,4)
})
test('a three-room cycle loses to unexplored routes, retaining the way out of a dead end',()=>{
 const m=fresh()
 for(const [a,b] of [[1,4],[4,5],[5,1]])noteTravel(m,a,b,'A')
 assert.equal(plan([portal(1,4,[cmd(121,3,3,0)]),portal(2,6)],m,{stage:'A'})[0].id,2)
 const old=fresh()
 old.visits['1/1/0/door']=4
 assert.equal(plan([portal(1,2)],old,{stage:'A',optional:[1]})[0]?.to,2)
})
test('an active mission takes a longer path over an unrelated reward',()=>{
 const m=fresh()
 m.graph={2:[3]}
 const gift=portal(1,4,[cmd(126,7,0,0,1)])
 assert.equal(plan([gift,portal(2,2)],m,{goals:[3]})[0].to,2)
})
test('leave an optional room prompt without spending or overriding manual controls',()=>{
 const menu=['Enter memory room','Leave']
 const pick=(opts={},leave=[])=>decide(menu,opts,'',[[cmd(201,0,4)],leave]).index
 assert.equal(pick(),1)
 assert.equal(pick({auto:false}),null)
 assert.equal(pick({avoid:['Leave']}),null)
 assert.equal(pick({},[cmd(125,1,0,1)]),null)
 assert.equal(decide(['Enter','Leave'],{},'',[[cmd(201,0,4)],[]],new Set(),new Set(),[0]).index,1)
 assert.equal(decide(['Accept','Leave'],{},'', [[],[]],new Set(),new Set(),[0]).index,null)
})
test('read only open journal objectives and match current phone notes to maps',()=>{
 const api={getQuestsAvailable:()=>[1],getQuestObjectives:()=>[1,2],getQuestObjectiveStatus:(_,i)=>i===1?'completed':'normal'}
 const quests=[null,{objectives:['secret','Go to Park','Go to the school']}]
 const notes=[{variableId:4,chadNotes:[{relLevel:3,note:'Go to Market'},{relLevel:4,note:'Go to Park'}]}]
 const data=readMissions(api,quests,notes,{4:3})
 assert.deepEqual(data,['Go to the school','Go to Market'])
 const f=missionRoute(data,[null,{name:'Home'},{name:'School Outside'},{name:'MemoryRoom'},{name:'Market'}])
 assert.deepEqual(f.goals,[2,4])
 assert.deepEqual(f.optional,[3])
})
test('choose only visible reachable world destinations and skip the current selection',()=>{
 const entries=[8,9,10].map(n=>({'Map Transfer ID':String(n),'Map Transfer X':'1','Map Transfer Y':'3'}))
 const sprites=[{visible:true},{visible:false},{visible:true}]
 assert.equal(worldIndex(entries,sprites,0,[9,10],{}),2)
 assert.equal(worldIndex(entries,sprites,0,[9],{}),-1)
 entries[2]['Map Transfer ID']='bad()'
 assert.equal(worldIndex(entries,sprites,0,[10],{}),-1)
})
test('hidden destinations may be omitted, shifted icons cannot be trusted',()=>{
 const entries=[8,9,10].map(n=>({'Map Transfer ID':String(n),'Map Transfer X':'1','Map Transfer Y':'3','X Location':String(n),'Y Location':'7'}))
 const icons=[8,9].map(x=>({x,y:7,visible:true}))
 assert.equal(worldIndex(entries,icons,0,[9],{}),1)
 assert.equal(worldIndex(entries,[icons[0],{x:10,y:7,visible:true}],0,[9],{}),-1)
})
test('a named character or time is not a map when a phone location is available',()=>{
 const api={getQuestsAvailable:()=>[]}
 const r=[{variableId:4,chadNotes:[{relLevel:0,note:'Speak to Mira in the afternoon',loc:'Home'}]}]
 const data=readMissions(api,[],r,{},{})
 assert.deepEqual(missionRoute(data,[null,{name:'Mira'},{name:'Home'},{name:'Afternoon'}],new Map([[data[0],'Home']])).goals,[2])
})
test('reopen only a bounded route toward a known unvisited exit when local choices run out',()=>{
 const {recoverTarget}=require('./planner.js')
 const m={maps:{1:1,2:2},graph:{1:[2],2:[1,3]},visits:{'1/1/0/door':4},edges:{'1/2':4}}
 const p=analyze(1,[portal(1,2)],state,m,[],[],{stage:'q'})
 assert.deepEqual(targets(1,p.events,m),[])
 assert.equal(recoverTarget(1,p.events,m,{stage:'q'}).to,2)
 assert.equal(recoverTarget(1,p.events,m,{stage:'q'}),undefined)
 assert.equal(recoverTarget(1,p.events,m,{stage:'r',optional:[3]}),undefined)
 m.failed={'1/1/1/1/0/door':2}
 assert.equal(recoverTarget(1,p.events,m,{stage:'f'}),undefined)
})
test('prefer useful map effects over activating duplicate cosmetic doors',()=>{
 const gate=portal(2,3), prop=portal(1,3)
 delete prop.event.destination
 prop.pages[0].list=[cmd(250),cmd(205),cmd(505),cmd(230)]
 assert.equal(plan([prop,gate])[0].id,2)
})
