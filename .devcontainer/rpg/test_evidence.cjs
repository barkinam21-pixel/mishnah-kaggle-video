'use strict'
const {test}=require('node:test'),assert=require('node:assert/strict')
const {readWorld,questFeed,messageFeed,rankWorld}=require('./evidence.js')
const parent={visible:true}
const point=(x,y,name='Pointer')=>({parent,x,y,opacity:255,visible:true,worldAlpha:1,worldVisible:true,
    worldTransform:{a:1,d:1,b:0,c:0,tx:x,ty:y},bitmap:{isReady:()=>true,url:'img/map/'+name+'.png'},
    getBounds(){return {x:x-12,y:y-12,width:24,height:24}}})
const entry=(x,id)=>({'X Location':x,'Y Location':180,'Map Transfer ID':id,'Map Transfer X':1,'Map Transfer Y':2})
const scene=()=>({_locations:[entry(10,4),entry(100,5),entry(300,6)],_locSprites:[point(100,180),point(300,180)],
    _charCurLocs:[point(77,120,'Char2'),point(123,120,'Char4BlankQuest'),point(300,120,'Char9Quest')],
    _charSprites:[point(10,120,'Char5Quest')]})
test('align grouped live icons after a hidden location, suppress blank identity, presence is not a quest',()=>{
 const w=readWorld(scene(),400,300)
 assert.deepEqual(w.map(x=>[x.id,x.index,x.sprite]),[[5,1,0],[6,2,1]])
 assert.deepEqual(w.flatMap(x=>x.markers.map(y=>[y.kind,y.contact])),[['presence',2],['blank',null],['quest',9]])
 assert.equal(rankWorld(w,5,[],{},[]).id,6)
 assert.equal(rankWorld(w,6,[],{},[]).id,5)
 const s=scene();s._charCurLocs=[point(100,120,'Char1')]
 assert.equal(rankWorld(readWorld(s,400,300),6,[],{},[]),undefined)
})
test('ignore hidden, unloaded, offscreen and orphaned sprites',()=>{
 for (const change of [{visible:false},{parent:null},{worldVisible:false},{worldAlpha:0},{opacity:0},
     {bitmap:{isReady:()=>false,url:'Char9Quest.png'}},{getBounds:()=>({x:500,y:100,width:20,height:20})}]) {
    const s=scene(); Object.assign(s._charCurLocs[2],change)
    assert.equal(readWorld(s,400,300)[1].markers.length,0)
 }
})
test('only visible types and objective ids, including string indices and contacts without notes',()=>{
 const system={getTypeQuests:(k,t)=>({Main:[1],Friend:[2]})[t],getQuestObjectives:id=>id===1?['1','2']:[0],
     _questsObjectivesCompleted:{1:['2']}}
 const quests={1:{objectives:['hidden','Go to Dock at noon','finished']},2:{objectives:['Meet at school']}}
 const rows=questFeed(system,quests,['Main','Friend'])
 assert.deepEqual(rows.map(o=>[o.key,o.text,o.status]),[['q1.1','Go to Dock at noon','active'],['q2.0','Meet at school','active']])
 assert.ok(!JSON.stringify(rows).includes('hidden'))
})
test('messages are restricted to received ids, no attachment or image paths are exposed',()=>{
 const rows=messageFeed({_receivedMessages:[1,2,2]},[{'Text':'hidden'},{'Text':'Meet at school'},{'Text Image Name':'private'}])
 assert.deepEqual(rows,[{id:1,text:'Meet at school',image:false},{id:2,text:'',image:true}])
})
const {missionLedger,selectTask,deferTask,observeOutcome,recoveryTick}=require('./mission.js')
const {analyze,recoverTarget,targets}=require('./planner.js')
test('all deferred goals reopen on a bounded independent recovery clock, without erasing door failures',()=>{
 const m={failed:{door:2}},l=missionLedger(m),rows=[{key:'talk',goals:[1]}]
 selectTask(l,rows,1,'A')
 deferTask(l,{mission:'talk',stage:'A'})
 assert.equal(selectTask(l,rows,1,'A'),undefined)
 const delays=[]
 for(let i=0;i<8;i++)delays.push(recoveryTick(l))
 assert.ok(delays[1]>delays[0] && delays.at(-1)<=30000)
 assert.equal(l.turn,0)
 assert.equal(selectTask(l,rows,1,'A').key,'talk')
 assert.equal(m.failed.door,2)
})
test('replay: exhausted linked doors reopen on a new stage and aimed recovery can take a known map',()=>{
 const memory={visits:{'8/7/0':1,'8/1/0/door':4},maps:{8:4,57:3,15:2},graph:{57:[15]},edges:{'8/57':4}}
 const cmd=(code,...parameters)=>({code,parameters})
 const data=[{event:{id:7,commands:1,trigger:1,distance:1},index:0,pages:[{conditions:{},list:[cmd(205,-1,{list:[cmd(37)]})]}]},
    {event:{id:1,commands:1,trigger:1,distance:1},index:0,pages:[{conditions:{},list:[cmd(201,0,57)]}]}]
 const focus={stage:'noon',goals:[15]}
 const p=analyze(8,data,{flags:{},vars:{},items:{}},memory,[],[],focus)
 assert.equal(targets(8,p.events,memory)[0].id,7)
 assert.equal(recoverTarget(8,p.events,memory,focus).to,57)
 assert.equal(recoverTarget(8,p.events,memory,focus),undefined)
})
test('a fresh physical transfer alone is not a task, verify both directions separately',()=>{
 const l=missionLedger({}),obs={map:8,items:{},proof:{v3:1}}
 observeOutcome(l,obs)
 l.pending={map:8,to:57,id:2,stage:'N'}
 observeOutcome(l,{...obs,map:57})
 l.pending={map:57,to:8,id:4,stage:'N'}
 observeOutcome(l,{...obs,map:57})
 assert.equal(l.milestones,0)
 assert.equal(l.skills['8/2/57'].success,1)
 assert.equal(l.skills['57/4/8'].failure,1)
})
test('ordinary menu cancel fires once, transient local pipe reconnects and backoff never pauses the agent',()=>{
 const source=require('node:fs').readFileSync(__dirname+'/runner.js','utf8')
 const game={running:true,busy:false,saving:false,status:{},record(){},pipe:{readyState:3}}
 require('node:vm').runInNewContext(source.slice(source.indexOf('const monitor='),source.indexOf('function worldPoint(')),game)
 assert.equal(game.bridgeReady(),false)
 game.pipe={readyState:0,open(){this.readyState=1},onmessage(){}}
 assert.equal(game.bridgeReady(),true)
 let count=0
 const win={active:true,visible:true,isOpen:()=>true,isCancelEnabled:()=>true,isHandled:s=>s==='cancel',processCancel(){count++}}
 assert.ok(game.leaveMenu(win))
 assert.equal(game.leaveMenu(win),false)
 assert.equal(count,1)
 assert.equal(game.running,true)
})
test('legacy selector follows the actual pointer after omissions and rejects duplicate coordinates',()=>{
 const {worldIndex}=require('./planner.js')
 const { _locations:locations,_locSprites:icons}=scene()
 assert.equal(worldIndex(locations,icons,1,[6],{}),2)
 assert.equal(worldIndex([...locations,entry(300,12)],icons,1,[6],{}),-1)
})
test('a deferred meeting does not justify travel or bypass an available blank marker',()=>{
 const rows=readWorld(scene(),400,300)
 assert.equal(rankWorld(rows,1,[],{},[],[9]).id,5)
 assert.equal(rankWorld(rows,1,[],{5:1},[],[9]),undefined)
 assert.equal(rankWorld(rows,1,[6],{},[],[9]).marker,undefined)
})
test('only a real next-period appointment with a known legal input permits time recovery',()=>{
 const {periodKey}=require('./evidence.js')
 const ctx={hour:'Noon',later:[{text:'Meet in the afternoon',goals:[9]}],flags:{1:true},actors:[1],
   labels:['','Allow Time Skip','In Memory','Enter Otherworld'],keys:{q:9},mapper:{81:'q'},
   common:{9:{name:'Advance Day Period Button Click'}},prefs:{}}
 assert.equal(periodKey(ctx),81)
 for(const patch of [{later:[{text:'Do not go to School tomorrow afternoon.',goals:[1]}]},{hour:'Afternoon'},{flags:{1:true,2:true}},{actors:[2]},{prefs:{avoid:['@wait']}},
  {keys:{}},{later:[]},{prefs:{auto:false}},{flags:{}},{later:[{text:'Meet in the morning',goals:[4]}]}])
    assert.equal(periodKey({...ctx,...patch}),undefined)
})
test('a contact without a note can still provide a visible location',()=>{
 const {phoneAgenda}=require('./mission.js')
 const agenda=phoneAgenda([{name:'Ana',id:44,level:2,note:'',loc:'Library'}],[null,{name:'Library'}],[],'Noon')
 assert.deepEqual(agenda.now[0].goals,[1])
})
test('a new high uses the actual prior value, autonomous gains need no landing or pending input',()=>{
 const l=missionLedger({})
 const see=v=>observeOutcome(l,{map:4,items:{},proof:{v104:v}})
 see(5); see(2)
 assert.deepEqual(see(7).changes,[['v104',2,7]])
 const {proofTrace}=require('./evidence.js')
 assert.equal(proofTrace(l,see(8)),undefined)
 l.landing={to:4,stage:'A',turn:2,marker:'quest',contact:104}
 l.turn=3
 assert.equal(proofTrace(l,{map:9,stage:'A'}),undefined)
 assert.equal(proofTrace(l,{map:4,stage:'A',id:2,effect:'milestone',gains:['v104']}).to,4)
})
test('a slow world scene never resends confirmation or follows cancellation with travel',async()=>{
 const src=require('node:fs').readFileSync(__dirname+'/runner.js','utf8')
 const scene={constructor:{name:'Scene_Worldmap'},_locations:[]}
 const g={monitor:{},SceneManager:{_scene:scene,isSceneChanging:()=>false},performance:{now:()=>8500},epoch:3,
    recover(){},pulseKey(){throw Error('unexpected input')}}
 require('node:vm').runInNewContext(src.slice(src.indexOf('async function handleWorld'),src.indexOf('let indexData')),g)
 for(const mode of ['sent','cancelled']) {
     g.worldHandled={scene,since:0,[mode]:true,sentAt:100}
     assert.equal(await g.handleWorld(),true)
 }
})
test('assembled modules never credit narration, a valid command or a prompt to the retired progress timer',()=>{
 for(const file of ['runner','access','mission','puzzle','travel','planner','decisions','evidence'])
     assert.equal(/\blastProgress\b/.test(require('node:fs').readFileSync(__dirname+'/'+file+'.js','utf8')),false,file)
})
test('unverified puzzle input cools down until a new position or stage, never repeats the same shot',()=>{
 const {missPuzzle,blockedPuzzle}=require('./puzzle.js')
 const l={turn:2,puzzleAttempt:{key:'4/2',action:'throw'}}
 const at={map:4,x:9,y:6}
 missPuzzle(l,at,'A',2)
 assert.equal(blockedPuzzle(l,at,'A',2),true)
 assert.equal(blockedPuzzle(l,{...at,x:10},'A',2),false)
 assert.equal(blockedPuzzle(l,at,'B',2),false)
 assert.equal(blockedPuzzle(l,at,'A',4),false)
 assert.equal(l.puzzleAttempt,undefined)
})
test('a verified neutral cancel is preferable to a costly side branch, serious prompts never auto-dismiss',()=>{
 const {decide}=require('./decisions.js')
 const labels=['Buy','Cancel'],effects=[[{code:125,parameters:[1,0,1]}],[]]
 const choose=(prompt,prefs={})=>decide(labels,prefs,prompt,effects).index
 assert.equal(choose('Options'),1)
 assert.equal(choose('Permanent decision'),null)
 assert.equal(choose('Options',{avoid:['cancel']}),null)
 assert.equal(choose('Options',{auto:false}),null)
 effects[1]=[{code:121,parameters:[1,1,0]}]
 assert.equal(choose('Options'),null)
})
test('live planner never touches inactive page contents or takes a door from the wrong page',()=>{
 const {activeRows,rememberActive}=require('./planner.js')
 const dormant=()=>{throw Error('read dormant page')}
 const p={trigger:0,conditions:{},list:[{code:121,parameters:[43,43,0],indent:0}]}
 const pages=[null,p,null]
 Object.defineProperty(pages,0,{get:dormant})
 Object.defineProperty(pages,2,{get:dormant})
 const lookup=id=>({event:()=>({pages}),_pageIndex:id===3?-1:1})
 const rows=activeRows([{id:1,trigger:0,commands:1,destination:{active:false,map_id:31}},{id:3}],lookup)
 assert.equal(rows.length,1)
 assert.equal(rows[0].index,1)
 assert.equal(rows[0].pages[0],undefined)
 assert.equal(rows[0].pages.length,2)
 assert.equal(rows[0].event.destination,null)
 const m={tasks:{'2/3':{pending:[[['flag',43,true]]]}},exitHints:['unlock/43/1/1']}
 const idx=rememberActive(m,1,rows,[],{})
 assert.deepEqual(idx[0].pages[0].gives,['flag/43'])
 assert.deepEqual(m.tasks,{})
 assert.deepEqual(m.exitHints,[])
 assert.equal(rememberActive(m,2,[],[],{}).length,1)
 assert.equal(rememberActive(m,1,[],[],{}).length,0)
})
test('active map memory contains bounded numeric evidence, not page scripts or dialogue',()=>{
 const {rememberActive}=require('./planner.js')
 const m={},p={trigger:1,conditions:{},list:[{code:101,parameters:['private']},{code:201,parameters:[0,3]}]}
 for(let i=1;i<=80;i++)rememberActive(m,i,[{event:{id:2},index:0,pages:[p]}],[],{})
 assert.ok(rememberActive(m,80,[],[],{}).length<=48)
 assert.ok(!JSON.stringify(m).includes('private'))
})
test('world travel through an interlude records the actual landing, retaining the following local meeting',()=>{
 const {traceTransit,verifyTrip,proofTrace}=require('./evidence.js')
 const l={turn:3,trip:{from:13,to:8,marker:'quest',contact:102,stage:'A',turn:2}}
 for (const map of [13,304,304,8]) traceTransit(l,map)
 const report=verifyTrip(l,8,[['v110',0,1]])
 assert.deepEqual(report.via,[304])
 assert.equal(report.ok,true)
 assert.equal(report.actual,8)
 assert.equal(l.trip,undefined)
 assert.equal(proofTrace(l,{map:13,id:2,stage:'A',effect:'milestone'}),undefined)
 l.turn++
 assert.equal(proofTrace(l,{map:8,id:11,stage:'B',effect:'milestone',gains:['v102']}).to,8)
 assert.equal(proofTrace(l,{map:8,id:11,stage:'B',effect:'milestone',gains:['v111']}),undefined)
 l.trip={from:8,to:9,turn:4}
 assert.equal(verifyTrip(l,4,[]).ok,false)
 assert.equal(l.landing,undefined)
})
test('period outcomes can only confirm the intended hour, outside quest proof',()=>{
 const {verifyPeriod}=require('./evidence.js')
 const l={period:{hour:'Noon',map:13,key:81},milestones:0}
 const r=verifyPeriod(l,'Afternoon',13,[])
 assert.equal(r.ok,true)
 assert.equal(l.milestones,0)
 assert.equal(l.period,undefined)
 l.period={hour:'Morning',map:13,key:81}
 assert.equal(verifyPeriod(l,'Evening',13,[]).ok,false)
})
test('an observed change at a new speaker prompts one return to a prior quest giver, never on movement alone',()=>{
 const {followUp}=require('./mission.js')
 const l=missionLedger({})
 const state={items:{},proof:{},map:1,gates:'a'}
 observeOutcome(l,state)
 function act(map,id,after,dialogue=true){
   l.pending={map,id,dialogue,gates:state.gates,items:JSON.stringify(state.items)}
   Object.assign(state,after)
   return observeOutcome(l,state)
 }
 act(1,10,{gates:'b'})
 act(1,4,{map:2},false)
 act(2,3,{map:3},false)
 assert.equal(followUp(l,3),undefined)
 act(3,8,{items:{2:1}})
 assert.equal(followUp(l,3).goals[0],1)
 act(3,3,{map:2},false)
 const saved=JSON.parse(JSON.stringify(l))
 assert.equal(followUp(saved,2).goals[0],1)
 act(2,4,{map:1},false)
 const raw=[{event:{id:10,trigger:0},pages:[{list:[{code:101}]}],index:0}]
 assert.equal(followUp(l,1,raw).event,10)
 assert.equal(followUp(JSON.parse(JSON.stringify(l)),1),undefined)
 act(1,10,{items:{}})
 assert.equal(followUp(l,1).goals[0],3)
 act(1,4,{map:3},false)
 act(3,12,{gates:'c'})
 assert.equal(followUp(l,3).goals[0],1)
 l.turn+=12
 assert.equal(followUp(l,3),undefined)
})
test('two quest icons at a single pointer preserve the requested meeting, blank icons never inherit an identity',()=>{
 const icons=[{kind:'quest',contact:1,confidence:1},{kind:'quest',contact:2,confidence:1}]
 const pick=markers=>rankWorld([{id:8,markers}],13,[8],{},[],[],2)
 assert.equal(pick(icons).marker.contact,2)
 assert.equal(pick([{kind:'blank',contact:null,confidence:1}]).marker.contact,null)
})
test('native end-of-list does not hide a world exit in a previously visited room',()=>{
 const {rememberActive}=require('./planner.js')
 const page={conditions:{},trigger:1,list:[{code:356,parameters:['WorldMap']},{code:0,parameters:[]}]}
 const m={}
 rememberActive(m,57,[{event:{id:1},pages:[page],index:0}],[],{})
 assert.equal(rememberActive(m,13,[],[],{})[0].pages[0].world,true)
})
test('a blank icon has no specific contact to claim an unrelated milestone',()=>{
 const l={turn:2,landing:{marker:'blank',to:8,stage:'A',turn:1}}
 assert.equal(require('./evidence.js').proofTrace(l,{map:8,id:3,stage:'A',effect:'milestone',gains:['v102']}),undefined)
})
