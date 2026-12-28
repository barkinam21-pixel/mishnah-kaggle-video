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
test('one exhausted quest intent cannot consume a different visible quest at the same event',()=>{
 const state={vars:{},flags:{},items:{},self:{}}
 const memory={visits:{},maps:{}},l=missionLedger(memory)
 const rows=[{key:'q1',goals:[7],journal:true},{key:'q2',goals:[7],journal:true}]
 const raw=[{event:{id:12,commands:1,trigger:0,x:4,y:4,distance:1},index:0,
  pages:[{conditions:{},trigger:0,list:[{code:101,parameters:[]}]}]}]
 const select=(mission)=>{
  const focus={stage:'Q',mission,cues:new Set([12])}
  const plan=analyze(7,raw,state,memory,[],[],focus)
  return targets(7,plan.events,memory,plan.goalMaps)[0]
 }
 observeOutcome(l,observation())
 assert.equal(selectTask(l,rows,7,'Q').key,'q1')
 const first=select('q1')
 memory.visits[first.key]=1
 l.pending={...step,id:12,key:first.key,mission:'q1',stage:'Q'}
 assert.equal(observeOutcome(l,observation()).effect,'unchanged')
 assert.equal(require('./mission.js').deferTask(l,{mission:'q1',stage:'Q'}),true)
 assert.equal(selectTask(l,rows,7,'Q').key,'q2')
 const second=select('q2')
 assert.ok(second,'a visible remaining quest must retain a legal interaction')
 assert.notEqual(second.key,first.key,'quest intents must have independent action history')
 l.pending={...step,id:12,key:second.key,mission:'q2',stage:'Q'}
 const verified=observeOutcome(l,observation({proof:{v102:4}}))
 assert.deepEqual(verified.gains,['v102'])
 assert.equal(verified.effect,'milestone')
 assert.equal(l.milestones,1)
 assert.equal(l.active,null)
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
test('idiomatic classroom language is not an instruction to pay',()=>{
 const {decide}=require('./decisions.js')
 const options=['Pay attention','Talk to the guide']
 assert.equal(decide(options,{},'Pay attention?', [[],[]]).index,0)
 assert.equal(decide(options,{},'', [[{code:125,parameters:[1,0,10]}],[]]).index,1)
 assert.equal(decide(['Pay 50 coins','Back'],{},'',[[],[]]).index,null)
})
test('a single confirmed positive Purity switch is selectable, never a loss or bundled effect',()=>{
 const {purityChoice}=require('./decisions.js')
 const on={code:121,parameters:[1,1,0]}, labels=['Help','Leave']
 const pick=(a,b=[],prefs={})=>purityChoice(labels,{purity:true,...prefs},[a,b],['','Path Purity'])
 assert.equal(pick([on]),0)
 assert.equal(pick([on],[],{purity:false}),null)
 assert.equal(pick([on],[on]),null)
 assert.equal(pick([{code:121,parameters:[1,1,1]}]),null)
 assert.equal(pick([on,{code:125,parameters:[1,0,1]}]),null)
 assert.equal(pick([on],[],{avoid:['Help']}),null)
 assert.equal(pick([on],[],{auto:false}),null)
 assert.equal(pick([{...on,indent:2}]),null)
})
test('respect exact negative page semantics only for engines with that rule and prefer an unlocked quest step',()=>{
 const {conditions}=require('./planner.js')
 const page={conditions:{variableValid:true,variableId:26,variableValue:-2}}
 assert.deepEqual(conditions(page,8,4),[['var',26,1,-2]])
 assert.deepEqual(conditions(page,8,4,{negativeExact:true}),[['var',26,0,2]])
 const state={flags:{},items:{},vars:{26:2},self:{}}
 const data=[{event:{id:1,commands:2,trigger:0,distance:1},pages:[{conditions:{},list:[{code:126,parameters:[5,0,0,1]}]}],index:0},
  {event:{id:4,commands:2,trigger:1,distance:16},pages:[{...page,list:[{code:122,parameters:[26,26,0,0,3]}]}],index:0}]
 const p=analyze(8,data,state,{maps:{},visits:{}},[],[],{rules:{negativeExact:true},story:new Set([26]),goals:[]})
 assert.equal(targets(8,p.events,{maps:{},visits:{}})[0].reason,'milestone')
})
test('opaque optional conversation can be dismissed safely, no accidental auto-decline',()=>{
 const {decide}=require('./decisions.js')
 const pick=(labels,prefs={},exit=[])=>decide(labels,prefs,'',[[{code:355,parameters:[]}],exit]).index
 assert.equal(pick(['Talk','Nevermind']),1)
 assert.equal(pick(['Talk','Nevermind'],{avoid:['Nevermind']}),null)
 assert.equal(pick(['Talk','Nevermind'],{auto:false}),null)
 assert.equal(pick(['Talk','Nevermind'],{},[{code:121,parameters:[1,1,0]}]),null)
 assert.equal(pick(['Accept','Decline']),null)
})
test('a jump back to the same conversation can be tried once with a plain exit',()=>{
 const {choiceEffects,decide}=require('./decisions.js')
 const cmd=(code,indent,...parameters)=>({code,indent,parameters})
 const labels=['Talk','Nevermind']
 const list=[cmd(118,0,'topics'),cmd(102,0,labels),cmd(402,0,0),cmd(101,1),cmd(119,1,'topics'),cmd(0,1),
     cmd(402,0,1),cmd(235,1,1),cmd(0,1),cmd(404,0)]
 const branches=choiceEffects(list,1,[])
 assert.equal(decide(labels,{},'',branches).index,0)
 assert.equal(decide(labels,{},'',branches,new Set(),new Set(),[0]).index,1)
 list[4].parameters=['other']
 assert.equal(decide(labels,{},'',choiceEffects(list,1,[])).index,1)
})
test('unblock an NPC on a relevant inventory or page change and preserve the guard otherwise',()=>{
 const {excludedEvents}=require('./mission.js')
 const l=missionLedger({}),o=observation()
 observeOutcome(l,o)
 l.pending={...step,items:'{}'}
 observeOutcome(l,o)
 assert.ok(excludedEvents(l,7,'Q','a').has(15))
 observeOutcome(l,observation({items:{1:1}}))
 assert.ok(!excludedEvents(l,7,'Q','a').has(15))
})
test('ambiguous or harmful purity labels and contradictory dialogue must not be approved',()=>{
 const {purityChoice}=require('./decisions.js')
 const choice=(s,body='')=>purityChoice(['Listen','Back'],{purity:true},
  [[{code:401,parameters:[body]},{code:121,parameters:[1,1,0]}],[]],['',s])
 for (const s of ['Reduce Purity','Erase Purity','Less Purity','Negative Purity']) assert.equal(choice(s),null,s)
 assert.equal(choice('Path Purity','You will permanently lose your sword.'),null)
})
test('a speculative story event must not outrank a confirmed explicit quest route',()=>{
 const state={flags:{},items:{},self:{},vars:{4:1}}
 const m={maps:{},visits:{}}, focus={story:new Set([4]),goals:[2]}
 const data=[{event:{id:3,commands:3,trigger:0,distance:1},index:0,pages:[{trigger:0,conditions:{variableValid:true,variableId:4,variableValue:1},list:[
  {code:111,parameters:[0,22,0]},{code:122,indent:1,parameters:[4,4,0,0,2]}]}]},
  {event:{id:4,commands:1,distance:5,trigger:1,destination:{map_id:2}},index:0,pages:[{trigger:1,conditions:{},list:[{code:201,parameters:[0,2]}]}]}]
 const p=analyze(1,data,state,m,[],[],focus)
 assert.equal(targets(1,p.events,m,p.goalMaps)[0].id,4)
})
test('resolve active story arms before expanding huge dormant calls, while unknown predicates stay opaque',()=>{
 const {storyPath}=require('./mission.js')
 const c=(code,indent,...parameters)=>({code,indent,parameters})
 const list=[c(111,0,1,7,0,55,0),c(117,1,1),c(0,1),c(412,0),
    c(111,0,1,7,0,3,0),c(101,1),c(122,1,7,7,0,0,4),c(0,1),c(412,0),c(117,0,1)]
 const state={vars:{7:3},flags:{},actors:[],items:{},self:{}}
 const story=new Set([7])
 const a=storyPath(list,state,story)
 assert.ok(a.match)
 assert.equal(a.commands.filter(x=>x.code===117).length,1)
 assert.equal(storyPath([c(111,0,12,'x'),...list.map(x=>({...x,indent:x.indent+1})),c(412,0)],state,story).match,false)
 const data=[{event:{id:3,commands:list.length,trigger:1,distance:5},index:0,pages:[{conditions:{},trigger:1,list}]}]
 const big=[null,{list:Array(4200).fill(c(108,0))}]
 const p=analyze(8,data,state,{maps:{},visits:{}},[],big,{story,storyPath})
 assert.equal(targets(8,p.events,{maps:{},visits:{}})[0].reason,'milestone')
})
test('display-only cache/layer prefixes retain live story arms but any extra script remains opaque',()=>{
 const {storyPath}=require('./mission.js')
 const c=(code,indent,...parameters)=>({code,indent,parameters})
 const cache="Galv.CACHE.load('pictures', 'Hero-smile'); "
 const prefix=[c(355,0,cache),c(655,0,cache),c(356,0,'LAYER 70 1 Room-name 0 0 255 5 0 0 0'),c(356,0,'LAYER REFRESH')]
 const gate=[c(111,0,1,5,0,1,0),c(122,1,5,5,0,0,2),c(0,1),c(412,0)]
 const check=rows=>storyPath(rows.concat(gate),{vars:{5:1},flags:{}},new Set([5])).match
 assert.equal(check(prefix),true)
 for (const row of [c(355,0,cache+'x()'),c(655,0,'change()'),c(356,0,'LAYER REFRESH; x()'),c(356,0,'quest add')])
    assert.equal(check([...prefix,row]),false)
})
test('the first transfer in a dormant arm is not a door and a new stage can use the same trigger',()=>{
 const {storyPath}=require('./mission.js')
 const c=(code,indent,...parameters)=>({code,indent,parameters})
 const list=[c(111,0,1,5,0,9,0),c(201,1,0,149),c(0,1),c(412,0),
  c(111,0,1,5,0,1,0),c(101,1),c(122,1,5,5,0,0,2),c(0,1),c(412,0),
  c(111,0,1,5,0,2,0),c(101,1),c(122,1,5,5,0,0,3),c(0,1),c(412,0)]
 const m={visits:{},maps:{}}
 const data=[{event:{id:4,commands:list.length,destination:{map_id:149,active:true},trigger:1,distance:1},index:0,pages:[{conditions:{},trigger:1,list}]}]
 const pick=n=>{
    const p=analyze(1,data,{vars:{5:n},items:{},flags:{}},m,[],[],{story:new Set([5]),storyPath,stage:String(n)})
    return targets(1,p.events,m,p.goalMaps)[0]
 }
 const t=pick(1)
 assert.equal(t.reason,'milestone')
 assert.ok(!t.to)
 assert.deepEqual(m.graph[1],[])
 m.visits[t.key]=1
 assert.equal(pick(1),undefined)
 assert.equal(pick(2).id,4)
})
test('an unlocked continuation yields the nearest world entrance and not a dormant, replay or spent page',()=>{
 const {atlas,continuations}=require('./planner.js')
 const page=(n,flag)=>({trigger:0,conditions:{variableValid:true,variableId:5,variableValue:-n,
     switch1Valid:!!flag,switch1Id:flag},list:[{code:122,indent:0,parameters:[5,5,0,0,n+1]}]})
 const door=to=>[{id:2,pages:[{trigger:1,conditions:{},list:[{code:201,indent:0,parameters:[0,to]}]}]}]
 const index=atlas({2:door(3),3:door(4),4:[{id:11,pages:[page(3),page(4)]}],5:[{id:1,pages:[page(3,1)]}],
   6:[{id:1,pages:[page(3),{trigger:0,conditions:{},list:[]}]}],7:[{id:9,pages:[page(3)]}]},[],{negativeExact:true})
 const state={vars:{5:3},flags:{}}
 const get=(map,blocked=[])=>continuations(index,state,new Set([5]),[7],[2,3],map,blocked)
 assert.deepEqual(get(1),[{key:'step/5/3/4/11',goals:[4],world:[3],text:'',event:11}])
 assert.deepEqual(get(3)[0].world,[])
 assert.deepEqual(get(4,[11]),[])
 state.vars[5]=0
 assert.deepEqual(get(1),[])
})
test('exhausting all local actions rotates immediately, even without an action to count',()=>{
 const {deferTask}=require('./mission.js')
 const l=missionLedger({}),rows=[{key:'a',goals:[8]},{key:'b',goals:[12]}]
 observeOutcome(l,observation())
 assert.equal(selectTask(l,rows,8,'S').key,'a')
 assert.equal(deferTask(l,{mission:'a',stage:'S'}),true)
 assert.equal(selectTask(l,rows,8,'S').key,'b')
 assert.equal(deferTask(l,{mission:'a',stage:'S'}),false)
 assert.equal(deferTask(l,{mission:'b',stage:'S'}),true)
 assert.equal(selectTask(l,rows,8,'S'),undefined)
 assert.equal(l.rotations,2)
 observeOutcome(l,observation({items:{4:1}}))
 assert.equal(selectTask(l,rows,8,'S').key,'a')
})
test('a guarded door is predicted only for a reachable active arm',()=>{
 const {storyPath}=require('./mission.js')
 const list=[{code:111,indent:0,parameters:[1,5,0,9,0]},{code:201,indent:1,parameters:[0,42]},{code:412,indent:0,parameters:[]}]
 const data=[{event:{id:1,trigger:1,commands:3,distance:1,destination:{map_id:42,active:true}},pages:[{trigger:1,conditions:{},list}],index:0}]
 for(const v of [8,9]){
   const m={visits:{},maps:{}}
   const p=analyze(1,data,{vars:{5:v},flags:{}},m,[],[],{storyPath,story:new Set([5])})
   assert.deepEqual(m.graph[1],v===9?[42]:[])
   if(v===8) assert.equal(targets(1,p.events,m,p.goalMaps).length,0)
 }
})
test('same-page failed delivery is eligible again only after inventory changes',()=>{
 const m={visits:{},maps:{}},l=missionLedger(m)
 const focus={stage:'A',mission:'delivery',cues:new Set([2])}
 const data=[{event:{id:2,trigger:0,commands:1,distance:1},index:0,pages:[{conditions:{},trigger:0,list:[{code:101,parameters:[]}]}]}]
 const pick=items=>{
    observeOutcome(l,observation({items}))
    const p=analyze(7,data,{vars:{},flags:{},items},m,[],[],focus)
    return targets(7,p.events,m,p.goalMaps)[0]
 }
 const t=pick({})
 m.visits[t.key]=1
 l.pending={id:2,map:7,page:0,mission:focus.mission,stage:'A',items:'{}'}
 assert.equal(pick({}),undefined)
 assert.equal(pick({3:1}).id,2)
})
test('a blocked staircase leads to an active meeting one map away, only until verified',()=>{
 const {atlas,unlockTasks}=require('./planner.js')
 const c=(code,...parameters)=>({code,parameters,indent:0})
 const page=(conditions,...list)=>({conditions,list,trigger:0})
 const flag=n=>({switch1Valid:true,switch1Id:n})
 const m={maps:{},visits:{}}
 const data=[{event:{id:2,commands:1,trigger:1,distance:3},pages:[page({},c(201,0,57))],index:0},
  {event:{id:3,commands:1,trigger:1,distance:1},pages:[page({},c(101)),page(flag(44),c(201,0,9))],index:0}]
 const a=atlas({57:[{id:14,pages:[page(flag(8),c(355,null),c(121,44,44,0),c(117,1)),page(flag(44))]}]},[])
 const state={flags:{8:true},items:{},self:{},vars:{}}
 const tasks=()=>unlockTasks(data,state,8,m,a,[],{})
 const first=tasks()
 assert.equal(first[0].event,14)
 assert.deepEqual(first[0].goals,[57])
 assert.deepEqual(unlockTasks(data,state,8,m,a,[],{},[57])[0].world,[57])
 assert.equal(unlockTasks([],state,57,m,a,[],{})[0].event,14)
 const active=[{event:{id:14,commands:3,trigger:0,distance:1},pages:[page(flag(8),c(355,null),c(121,44,44,0),c(117,1))],index:0}]
 const p=analyze(57,active,state,m,a,[],{cues:new Set([14])})
 assert.equal(targets(57,p.events,m)[0].id,14)
 state.flags[44]=true
 assert.deepEqual(tasks(),[])
})
test('an internal door with actual displacement is movement, not a milestone or a failed attempt',()=>{
 const l=missionLedger({})
 l.pending={...step,passage:true,x:2,y:6}
 assert.equal(observeOutcome(l,observation()).effect,'passage')
 assert.equal(l.noEffect,0)
 l.pending={...step,passage:true,x:2,y:3}
 assert.equal(observeOutcome(l,observation()).effect,'unchanged')
})
test('visible phone tasks keep separate identities, exact stages, actual heart tiers and hidden location rules',()=>{
 const {contacts}=require('./mission.js')
 const rel=(id,level,visible)=>({variableId:id,phoneDisplaySwitchId:visible,mapDisplaySwitchId:id,
    name:'Actor '+id,chadNotes:[{relLevel:String(level),note:'Meet me',loc:'Market'}]})
 const rows=contacts([rel(1,203,4),rel(2,1,4),rel(3,0,5),rel(6,9,4)],{vars:{1:203,2:1},flags:{4:true,1:true}})
 assert.deepEqual(rows.map(r=>[r.id,r.hearts,r.loc,r.note]),[[1,2,'Market','Meet me'],[2,0,'','Meet me'],[6,0,'','']])
})
test('available contacts rotate after real progress before considering sleep or repeating a recent contact',()=>{
 const {socialOrder}=require('./mission.js')
 const l=missionLedger({})
 observeOutcome(l,observation({proof:{v2:100}}))
 l.pending={...step,contact:2}
 observeOutcome(l,observation({proof:{v2:101}}))
 const rows=[{key:'a',contact:2,goals:[7]},{key:'b',contact:1,goals:[9]},{key:'z',rest:true,goals:[7]}]
 assert.deepEqual(socialOrder(l,rows,7).map(t=>t.key),['b','a','z'])
 assert.equal(selectTask(l,rows,7,'S').key,'b')
 assert.equal(selectTask(l,rows,9,'S').key,'b')
})
test('dialogue clues store only bounded numerical destinations, never quotes or speculative or negated orders',()=>{
 const {learnClue,dialogueTasks}=require('./mission.js')
 const m=missionLedger({}),infos=[null,{name:'Market'},{name:'Park'},{name:'Memory Room'}]
 for(const str of ['Do not go to the Market.','What if we go to the Market?','Meet me in the Memory Room.','I was at the Market.','Meet me in the Park or Market.'])
    learnClue(m,str,infos,3,'Morning')
 assert.equal(dialogueTasks(m,'Morning',[]).length,0)
 learnClue(m,'Meet me at the Market this evening.',infos,3,'Morning')
 assert.equal(dialogueTasks(m,'Morning',[]).length,0)
 assert.deepEqual(dialogueTasks(m,'Evening',[1])[0].world,[1])
 assert.doesNotMatch(JSON.stringify(m),/Market|Meet me/)
 m.turn+=25
 assert.deepEqual(dialogueTasks(m,'Evening',[1]),[])
})
test('equal notes retain distinct people and locations, sleep is deferred behind meetings',()=>{
 const {phoneAgenda}=require('./mission.js')
 const names=[null,{name:'Market'},{name:'Park'}]
 const rows=[1,2,3].map(id=>({id,name:'Friend',hearts:1,level:100,loc:id===1?'Park':'Market',
    note:id===3?'Go to sleep':'Find me'}))
 const a=phoneAgenda(rows,names,[],'Noon')
 assert.deepEqual(a.now.map(t=>t.goals),[[2],[1],[1]])
 assert.equal(new Set(a.now.map(t=>t.key)).size,3)
 assert.deepEqual(a.now.map(t=>t.rest),[false,false,true])
})
test('integrated contact planning picks a different visible person over sleep and honors the live hour',()=>{
 const fs=require('node:fs'),vm=require('node:vm')
 const source=name=>fs.readFileSync(__dirname+'/'+name+'.js','utf8')
 const runner=source('runner')
 const current=runner.slice(runner.indexOf('function currentMission('),runner.indexOf('let focusNow,worldHandled'))
 const game={window:null,$gameMap:{mapId:()=>1},$dataMapInfos:[null,{name:'Home'},{name:'Market'}],
    $dataSystem:{switches:['','Phone Collected','Noon','Afternoon'],variables:['','Quest A','Quest B']},
    $gameSystem:{_relationshipData:[
        {name:'Alice',variableId:1,phoneDisplaySwitchId:4,chadNotes:[{relLevel:2,note:'Go to sleep',loc:'Home'}]},
        {name:'Sam',variableId:2,phoneDisplaySwitchId:5,chadNotes:[{relLevel:105,note:'Meet at noon',loc:'Market'}]}
    ]},memory:{},indexData:[],pageRules:{},preferences:{auto:true}}
 game.window=game
 vm.runInNewContext(source('evidence')+'\n'+source('puzzle')+'\n'+source('planner')+'\n'+source('mission')+'\nlet agendaCache;\n'+current,game)
 const get=(flags,raw=[])=>game.currentMission({flags:{1:true,4:true,5:true,...flags},vars:{1:2,2:105}},raw)
 const noon=get({2:true})
 assert.equal(noon.contact,2)
 assert.equal(noon.goals[0],2)
 assert.equal(noon.people[1].hearts,1)
 const ledger=game.missionLedger(game.memory)
 ledger.turn=12
 ledger.followUp={map:1,id:4,turn:ledger.turn}
 const raw=[{event:{id:4,trigger:0,hazard:false,destination:null},pages:[{list:[{code:101}]}],index:0}]
 const returning=get({2:true},raw)
 assert.equal(returning.mission,'return/1/4/12')
 assert.deepEqual(Array.from(returning.goals),[1])
 assert.equal(get({3:true}).contact,1)
 assert.equal(get({2:true,5:false}).people.length,1)
})
test('memory pressure has a bounded threshold and stays inert without browser heap evidence',()=>{
 const {memoryPressure}=require('./mission.js')
 assert.equal(memoryPressure(),false)
 assert.equal(memoryPressure({usedJSHeapSize:89,jsHeapSizeLimit:100}),false)
 assert.equal(memoryPressure({usedJSHeapSize:90,jsHeapSizeLimit:100}),true)
})
test('leave a rest menu without spending time when safe, never consent to skipping the week',()=>{
 const {decide}=require('./decisions.js')
 const labels=['Rest','Skip to Weekend','Nevermind']
 const pick=(exit=[],prefs={})=>decide(labels,prefs,'',[[{code:117,parameters:[7]}],[{code:112,parameters:[]}],exit]).index
 assert.equal(pick(),2)
 assert.equal(pick([{code:121,parameters:[1,1,0]}]),null)
 assert.equal(pick([],{auto:false}),null)
 assert.equal(pick([],{avoid:['Nevermind']}),null)
})
test('route from an interior to a known active world map entrance without inventing a door',()=>{
 const {atlas}=require('./planner.js')
 const page=(code,parameters,conditions={})=>({conditions,list:[{code,parameters,indent:0}],trigger:1})
 const index=atlas({2:[{id:1,pages:[page(201,[0,3])]}],3:[{id:2,pages:[page(356,[1],{switch1Valid:true,switch1Id:8})]}]})
 const m={maps:{1:1,2:1,3:1},visits:{},graph:{2:[3],3:[]}}
 const data=[4,2].map(n=>({event:{id:n,commands:1,trigger:1,distance:n===4?1:7},index:0,pages:[page(201,[0,n])]}))
 const go=flags=>{
  const plan=analyze(1,data,{vars:{},items:{},flags},m,index,[],{goals:[5],worldGoals:[5],explore:true})
  return targets(1,plan.events,m,plan.goalMaps)[0]
 }
 assert.equal(go({8:true}).id,2)
 assert.equal(go({8:true}).reason,'route')
 assert.equal(go({}).id,4)
 assert.deepEqual(m.graph[3],[])
})
test('turning off a required switch is not a quest action',()=>{
 const {decide}=require('./decisions.js')
 assert.equal(decide(['Talk','Mystery'],{},'',[[],[{code:121,parameters:[5,5,1]}]],new Set(),new Set(['flag/5'])).index,0)
})
test('distinguish a campus entrance from an inside meeting and identify the scheduled lesson',()=>{
 const {meetingPlan}=require('./mission.js')
 const meeting={world:[11],goals:[11,7],text:'Find the guide after the gym lesson'}
 const raw=[{event:{id:4,trigger:1,commands:100},index:0,pages:[{conditions:{switch1Valid:true,switch1Id:3},
   list:[{code:102,parameters:[['Pay attention','Read']]},{code:117,parameters:[5],indent:0}]}]}]
 const common={5:{name:'Advance Time Period'}}
 const get=(map,clock,rows=raw)=>meetingPlan(meeting,map,clock,rows,['','','','Morning'],common)
 assert.deepEqual(get(11,'Morning').goals,[7])
 assert.equal(get(7,'Morning').event,4)
 assert.equal(get(7,'Noon').event,undefined)
 assert.equal(get(7,'Morning',[...raw,...raw]).event,undefined)
 assert.deepEqual(get(10,'Morning').world,[11])
})
