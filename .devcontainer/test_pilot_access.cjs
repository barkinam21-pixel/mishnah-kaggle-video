'use strict'
const assert=require('node:assert/strict'),vm=require('node:vm'),fs=require('node:fs')
const access=require('./hermes_access/access.js')
const scope={...access,module:{},Promise}
vm.runInNewContext(fs.readFileSync(__dirname+'/hermes_access/launch.js','utf8'),scope)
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
async function scenario({online=false,state='stopped',budget=true,available=true,fail=false,changed=false,chatDuring=false,expired=false,unknown=false,openFails=false,refreshSlow=false,refreshFails=false}){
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
 const waking=!openFails&&!online&&state==='stopped'&&!chatDuring&&!changed&&!unknown&&budget&&available&&!expired&&!refreshSlow&&!refreshFails
 const reject=!online&&(openFails||fail||!state||(!chatDuring&&state==='stopped'&&(refreshFails||unknown||(!changed&&(!budget||!available||expired||refreshSlow)))))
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
;(async()=>{
 await tabCases(scope.reenterTab)
 for(const s of [{online:true},{state:'active'},{},{budget:false},{available:false},{state:null},{fail:true},{changed:true},{chatDuring:true},{expired:true},{unknown:true},{changed:true,budget:false},{openFails:true},{refreshSlow:true},{refreshFails:true}])await scenario(s)
 console.log('PASS 15 launcher paths, 12 tab continuation cases plus parser checks')
})().catch(e=>{console.error(e);process.exitCode=1})
