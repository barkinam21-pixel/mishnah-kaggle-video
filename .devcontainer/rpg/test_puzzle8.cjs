const {test}=require('node:test'),assert=require('node:assert/strict')
const {projectileTool,projectileTarget,verifiedHit}=require('./puzzle.js')
function fixture(){
 const c=(code,...parameters)=>({code,parameters})
 const labels=['','Rock Pick Up','Ready to Throw Rock','Enter Otherworld']
 const common=[null,{name:'Ready Rock Throw',list:[c(111,0,1,1),c(121,2,2,0),c(121,2,2,1)]}]
 const config={'Premade 1':"-1,'m',12,18,'Ball(8,5)',130,'|s(A:on)',[1],null,null,1"}
 const state={flags:{1:true,3:true},self:{}}
 const event={id:4,commands:1,trigger:0,x:6,y:8}
 const data=[{event,index:0,pages:[{list:[c(108,'<projEffect:1>')]},{conditions:{selfSwitchValid:true,selfSwitchCh:'A'}}]}]
 return {labels,common,config,state,data}
}
test('only resolve a configured map projectile and the actual bound key',()=>{
 const {labels,common,config,state}=fixture()
 const get=()=>projectileTool(state,labels,common,{r:1},{82:'r'},config)
 assert.equal(get().key,82)
 assert.equal(get().range,12)
 state.flags[3]=false
 assert.equal(get(),null)
 state.flags[3]=true
 config['Premade 1']=config['Premade 1'].replace('s(A:on)','c(9)')
 assert.equal(get(),null)
})
test('require a unique marked non-hazard and a game-observed effect, never a consumed item alone',()=>{
 const {data,state}=fixture()
 assert.equal(projectileTarget(data).id,4)
 assert.equal(projectileTarget([...data,...data]),null)
 data[0].event.hazard=true
 assert.equal(projectileTarget(data),null)
 state.flags[1]=false
 const shot={map:7,id:4}
 assert.equal(verifiedHit(shot,state),false)
 state.self['7,4,A']=true
 assert.equal(verifiedHit(shot,state),true)
})
test('replanning to a firing position does not inherit a failed walk-to-target oscillation',()=>{
 const {verifyLeg,missionLedger}=require('./mission.js')
 const l=missionLedger({}), t={id:3,stage:'S'}, now={map:2,x:1,y:1}
 verifyLeg(l,t,now);verifyLeg(l,t,now)
 assert.equal(verifyLeg(l,{...t,mode:'aim'},now),false)
 assert.equal(verifyLeg(l,t,now),true)
})
test('a stale local switch is not a fresh hit and unavailable targets do not erase a journal task',()=>{
 const {puzzlePlan}=require('./puzzle.js')
 const {state,labels,common,config,data}=fixture()
 const plan={goals:[18],mission:'delivery',cues:new Set(),optional:[],stage:'A'}
 const ctx={preferences:{},$dataSystem:{switches:labels},window:{Yanfly:{Param:{BCEList:{r:1}}},
    Input:{keyMapper:{82:'r'}},PluginManager:{parameters:()=>config},$dataCommonEvents:common},
    indexData:[{id:1,map:8,pages:[{unlocks:[1]}]}]}
 const vm=require('node:vm')
 vm.runInNewContext(require('node:fs').readFileSync(__dirname+'/puzzle.js','utf8'),ctx)
 ctx.puzzlePlan(state,7,[],plan)
 assert.equal(plan.mission,'delivery')
 state.self['7,4,A']=true
 ctx.puzzlePlan(state,7,data,plan)
 assert.equal(plan.puzzle,undefined)
 assert.equal(verifiedHit({map:7,id:4,initial:true},state),false)
})
