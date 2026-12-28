'use strict'
const {test}=require('node:test')
const assert=require('node:assert/strict')
const {travelLeg}=require('./travel.js')
const {analyze,atlas,passed,progressed}=require('./planner.js')
function grid(size,wall=()=>false) {
    const parked={pos:()=>false}
    const map={width:()=>size,height:()=>size,boat:()=>parked,ship:()=>parked,airship:()=>parked,
        distance:(x,y,a,b)=>Math.abs(a-x)+Math.abs(b-y),isCounter:()=>false,
        roundXWithDirection:(x,d)=>x+Number(d===6)-Number(d===4),
        roundYWithDirection:(y,d)=>y+Number(d===2)-Number(d===8),
        isValid:(x,y)=>x>=0 && y>=0 && x<size && y<size}
    const player={x:1,y:1,vehicle:()=>null,canPass:(x,y,d)=>
        !wall(map.roundXWithDirection(x,d),map.roundYWithDirection(y,d))}
    return {map,player}
}
test('detour beyond 8192 explored tiles and yield to cancellation',async()=>{
    const {map,player}=grid(200,(x,y)=>x===100 && y<196)
    const goal={x:150,y:1,trigger:1}
    let yields=0
    const leg=await travelLeg(map,player,goal,[],async()=>++yields)
    assert.ok(yields>=8)
    assert.ok(leg.steps<=12)
    assert.equal(await travelLeg(map,player,goal,[],async()=>false),undefined)
})
test('bump a solid touch exit, record arrivals and skirt unrelated events',async()=>{
    const {map,player}=grid(30)
    const door={id:1,x:2,y:1,trigger:1,normal_priority:true}
    const bump=await travelLeg(map,player,door,[])
    assert.ok(bump.bump && bump.direction===6)
    const goal={...door,x:6,normal_priority:false}
    assert.ok((await travelLeg(map,player,goal,[])).arrives)
    assert.notEqual((await travelLeg(map,player,goal,[{...door,id:2,commands:1}])).direction,6)
    assert.notEqual((await travelLeg(map,player,goal,[{x:3,y:1,hazard:true}])).direction,6)
})
test('actor and variable conditions, distant actor supplies and indirect doors',()=>{
    const command=(code,...parameters)=>({code,parameters})
    const page=(...list)=>({trigger:0,conditions:{},list})
    const entry=(id,...pages)=>({id,pages})
    const catalog=atlas({3:[entry(1,page(command(129,7,0)))],
        4:[entry(1,page(command(201,1,2,4,5)))]},[])
    const event={id:1,trigger:0,commands:1}
    const state={actors:[],vars:{2:3,4:8,5:10},flags:{},self:{},items:{}}
    const memory={maps:{}}
    const data=[{event,index:0,pages:[page(command(111,4,7,0),command(111,1,4,1,5,1)),
        {...page(command(201,0,8,1,1)),conditions:{actorValid:true,actorId:7}}]}]
    const plan=analyze(1,data,state,memory,catalog)
    assert.ok(plan.goalMaps.has(3))
    assert.ok(plan.missing.has('actor/7'))
    assert.deepEqual(plan.events[0].routes[4],[3])
    assert.ok(progressed(state,{...state,actors:[7]},memory.tasks))
    assert.ok(progressed(state,{...state,vars:{...state.vars,4:11}},memory.tasks))
    assert.ok(passed(['actor',7],{actors:[7]}))
})
test('reach a firing position instead of trying to walk through an impassable puzzle barrier',async()=>{
    const {map,player}=grid(32,(x,y)=>y===13)
    const goal={id:5,x:1,y:17,normal_priority:true,trigger:0}
    assert.equal(await travelLeg(map,player,goal,[]),false)
    goal.aim={dx:9,dy:6,range:11}
    const shot=await travelLeg(map,player,goal,[])
    assert.equal(shot.direction,2)
    assert.equal(shot.steps,10)
    assert.equal(shot.arrives,false)
})
