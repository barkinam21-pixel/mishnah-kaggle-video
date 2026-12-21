'use strict'
const assert=require('node:assert/strict'),vm=require('node:vm'),fs=require('node:fs')
const access=require('./test_fixtures/legacy_access/access.js')
const scope={...access,module:{},Promise}
vm.runInNewContext(fs.readFileSync(__dirname+'/test_fixtures/legacy_access/launch.js','utf8'),scope)
const connect=scope.module.exports
const row='Account\nbarkinam21-pixel · Codespaces\n$0.00 / $0.00 spent\n100%\nUsage blocked'
assert(access.blocked([row]))
for(const r of [row.replace('pixel','else'),row.replace('$0.00 /','$1.00 /'),row.replace('Usage blocked','Usage allowed')])assert(!access.blocked([r]))
assert(!access.blocked([row,row]))
const usage='Codespaces compute 2-core\n12.9 hr\n$0.18\n$2.32\n$0\nCodespaces compute 4-core\n16.98 hr\n$0.36\n$6.11\n$0\nCodespaces storage\n8.89 GB-month\n$0.07\n$0.62\n$0'
assert(access.enough(usage))
for(const bad of ['','Codespaces unknown',usage+'\nCodespaces unknown',usage.replace('16.98','26.65'),usage.replace('8.89','15'),usage.replace('GB-month','hr'),usage.replace('$0\n','$4\n')])assert(!access.enough(bad))
assert(access.current('Timeframe: Current month Group by: SKUs Usage for Dec 1 - Dec 31, 2026.',new Date('2026-12-16')))
assert(!access.current('Timeframe: Current month Group by: SKUs Usage for Nov 1 - Nov 30, 2026.',new Date('2026-12-16')))
const calendarCases=[
 ["2026-12-20","Dec 1 - Dec 31, 2026.",true],
 ["2026-12-20","Dec 1 - Dec 01, 2026.",false],
 ["2026-12-20","Dec 1 - Dec 5, 2026.",false],
 ["2026-12-20","Dec 1 - Dec 32, 2026.",false],
 ["2026-12-20","Nov 1 - Nov 30, 2026.",false],
 ["2026-12-20","Dec 1 - Dec 31, 2025.",false],
 ["2026-12-20","Dec 1 - Dec 31, 2026. Usage for Nov 1 - Nov 30, 2026.",false],
 ["2028-02-16","Feb 1 - Feb 29, 2028.",true],
 ["2027-02-16","Feb 1 - Feb 29, 2027.",false],
 ["2027-02-16","Feb 1 - Feb 28, 2027.",true],
 ["2027-04-16","Apr 1 - Apr 30, 2027.",true],
 ["2027-04-16","Apr 1 - Apr 31, 2027.",false]
]
for(const [date,range,expected] of calendarCases){
 assert.equal(access.current('Timeframe: Current month Group by: SKUs Usage for '+range,new Date(date)),expected,range)
}
async function scenario({noOwner=false,online=false,state='stopped',budget=true,available=true,fail=false,changed=false,chatDuring=false,expired=false,unknown=false,openFails=false,refreshSlow=false,refreshFails=false}){
 let starts=0,checks=0,focus=null,attempts=0,portals=0,clock=0
 const closed=[]
 const io={now:()=>clock,notice(){},close(id){closed.push(id)},focus(id){focus=id},async open(url){if(openFails&&url.startsWith(access.USAGE))throw Error('fixture open failed');if(url===access.CS&&++portals===2){if(refreshFails)throw Error('fixture fresh portal open failed');if(refreshSlow)clock=36000;return url+'#fresh-fixture'}if(url===access.START)starts++;return url},
 async reenter(){attempts++;return true},
 async wait(url){
  if(url===access.CS)return state // The initial document stays stale.
  if(url===access.CS+'#fresh-fixture')return unknown?null:changed?'active':state
  if(url===access.BUDGET)return budget?'blocked':null
  if(url.startsWith(access.USAGE)){if(expired)clock=36000;return available?'allowance':null}
  if(url===access.APP+'/entry'&&(online||(!fail&&++checks>=(chatDuring?2:3))))return 'chat'
 }}
 if(!noOwner)io.ownerStart=()=>io.open(access.START)
 const waking=!noOwner&&!openFails&&!online&&state==='stopped'&&!chatDuring&&!changed&&!unknown&&budget&&available&&!expired&&!refreshSlow&&!refreshFails
 const reject=noOwner||!online&&(openFails||fail||!state||(!chatDuring&&state==='stopped'&&(refreshFails||unknown||(!changed&&(!budget||!available||expired||refreshSlow)))))
 if(reject)await assert.rejects(connect(io))
 else{await connect(io);assert.equal(focus,access.APP+'/entry')}
 assert.equal(starts,Number(waking))
 assert.equal(closed.includes(access.START),waking&&!reject)
 assert(attempts<=6)
 if(!online&&state==='stopped'&&!changed&&!chatDuring&&!openFails&&!refreshFails){
  const retained=unknown?access.CS+'#fresh-fixture':!budget?access.BUDGET:!available?access.USAGE+'?period=3&group=2':null
  if(retained){assert.equal(focus,retained);assert(!closed.includes(retained))}
 }
 if(state===null){assert.equal(focus,access.CS);assert(!closed.includes(access.CS))}
 if(openFails){assert(closed.includes(access.BUDGET));assert(closed.includes(access.CS))}
 if(expired||refreshSlow||refreshFails)assert(closed.includes(access.BUDGET))
 if(!online&&state==='stopped'&&!chatDuring&&!openFails)assert.equal(portals,2)
}
async function tabCases(reenter){
 const home=access.APP+'/home',entry=access.APP+'/entry'
 const cases=[
  [{url:home},false,true,0],
  [{url:home,active:true},true,true,0],
  [{url:home+'/'},false,true,0],
  [{url:home+'?joining'},false,true,0],
  [{url:entry,status:'complete'},false,true,1],
  [{url:entry,status:'loading'},false,true,0],
  [{url:entry,active:true},false,false,0],
  [{url:entry},true,false,0],
  [{url:'https://github.com/login',status:'loading'},false,false,0],
  [{url:'https://example.org/'},false,false,0],
  [{status:'loading'},false,true,0],
  [{url:home+'/unrelated'},false,false,0]
 ]
 for(const [tab,touched,keep,reloads] of cases){
  let count=0
  const api={tabs:{get:async()=>tab,reload:async()=>{count++}}}
  assert.equal(await reenter(api,1,new Set(touched?[1]:[])),keep)
  assert.equal(count,reloads)
 }
}
async function pollingCases(source,access){
 const cases=[
  {name:'healthy',want:'ready',portal:false},
  {name:'hung initial chat',want:'ready',portal:true},
  {name:'late initial chat',want:'ready',portal:true},
  {name:'transient rejection',want:'ready',portal:false},
  {name:'hung portal',want:'retry',portal:true,focus:access.CS},
  {name:'hung budget',want:'retry',portal:true,focus:access.BUDGET},
  {name:'late budget',want:'retry',portal:true,focus:access.BUDGET}
 ]
 const results=[]
 for(const c of cases){
  let clock=0,next=0,ready=false,focus=null,chatProbes=0
  const timers=new Map(),tabs=new Map(),opened=[],nodes={info:{},again:{hidden:false},direct:{}}
  const schedule=(fn,ms)=>{const id=++next;timers.set(id,{fn,at:clock+ms});return id}
  const never=()=>new Promise(()=>{})
  const later=(value,ms)=>new Promise(r=>schedule(()=>r(value),ms))
  const api={tabs:{onActivated:{addListener(){}},async create({url,active}){const id=++next;opened.push(url);tabs.set(id,{url,active});return {id}},async get(id){return tabs.get(id)},async reload(){},async remove(id){tabs.delete(id)},async update(id,{active}){const tab=tabs.get(id);tab.active=active;focus=tab.url},async sendMessage(id){
    const {url}=tabs.get(id)
    if(url===access.APP+'/entry'){
     chatProbes++
     if(c.name==='healthy')return 'chat'
     if(c.name==='transient rejection'){if(chatProbes===1)throw Error('no receiver');return 'chat'}
     if(c.name==='hung initial chat'||c.name==='late initial chat'){
      if(opened.includes(access.CS))return 'chat'
      return c.name==='hung initial chat'?never():later('chat',6000)
     }
     return 'pending'
    }
    if(url===access.CS){if(c.name==='hung portal')return never();return c.name.includes('budget')?'stopped':'active'}
    if(url===access.BUDGET)return c.name==='hung budget'?never():later('blocked',17000)
    if(url.startsWith(access.USAGE))return 'allowance'
    throw Error('unexpected tab')
  }}}
  vm.runInNewContext(source,{...access,chrome:api,document:{getElementById:id=>nodes[id]},navigator:{locks:{request:async(_name,_opts,fn)=>fn({})}},window:{close(){ready=true}},Date:{now:()=>clock},performance:{now:()=>clock},setTimeout:schedule,clearTimeout:id=>timers.delete(id)})
  for(let step=0;step<500;step++){
   await new Promise(setImmediate)
   if(ready||!nodes.again.hidden)break
   const nextTimer=[...timers.entries()].sort((a,b)=>a[1].at-b[1].at)[0]
   if(!nextTimer)break
   const [id,{fn,at}]=nextTimer;timers.delete(id);clock=at;fn()
  }
  const got=ready?'ready':nodes.again.hidden?'stalled':'retry'
  try{
   assert.equal(got,c.want,c.name)
   assert.equal(opened.includes(access.CS),c.portal,c.name)
   assert.equal(opened.includes(access.START),false,c.name)
   if(c.focus)assert.equal(focus,c.focus,c.name)
   results.push([c.name,'PASS',clock])
  }catch(e){results.push([c.name,'FAIL',e.message,got,clock])}
 }
 return results
}
async function clockCases(connect,access){
 const cases=[
  ['fresh',20000,20000,true],['exact deadline',35000,35000,true],
  ['monotonic expired',35001,1000,false],['wall expired during suspension',1000,35001,false],
  ['wall clock backwards',1000,-1,false],['monotonic backwards',-1,1000,false],
  ['invalid monotonic clock',NaN,1000,false],['invalid wall clock',1000,NaN,false]
 ]
 const results=[]
 for(const [name,mono,wall,expected] of cases){
  let portals=0,starts=0,checks=0,elapsed=false
  const io={now:()=>elapsed?mono:0,wallNow:()=>elapsed?wall:0,notice(){},close(){},focus(){},async reenter(){return true},
   async open(url){if(url===access.CS)return url+'#'+ ++portals;if(url===access.START)starts++;return url},
   async wait(url){if(url===access.CS+'#1')return 'stopped';if(url===access.CS+'#2'){elapsed=true;return 'stopped'}
    if(url===access.BUDGET)return 'blocked';if(url.startsWith(access.USAGE))return 'allowance';if(url===access.APP+'/entry'&&++checks>=3)return 'chat'}
  }
  io.ownerStart=()=>io.open(access.START)
  let ok=true;try{await connect(io)}catch{ok=false}
  results.push([name,ok===expected&&starts===Number(expected)])
 }
 return results
}
;(async()=>{
 for(const [name,ok] of await clockCases(connect,access))assert(ok,name)
 await tabCases(scope.reenterTab)
 for(const s of [{noOwner:true},{online:true},{state:'active'},{},{budget:false},{available:false},{state:null},{fail:true},{changed:true},{chatDuring:true},{expired:true},{unknown:true},{changed:true,budget:false},{openFails:true},{refreshSlow:true},{refreshFails:true}])await scenario(s)
 const polling=await pollingCases(fs.readFileSync(__dirname+'/test_fixtures/legacy_access/launch.js','utf8'),access)
 for(const [name,status,detail] of polling)assert.equal(status,'PASS',name+': '+detail)
 console.log('PASS 16 launcher paths, 12 tab continuation cases, 7 browser polling cases, 8 dual-clock freshness cases plus parser checks')
})().catch(e=>{console.error(e);process.exitCode=1})
