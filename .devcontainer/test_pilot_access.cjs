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
async function scenario({online=false,state='stopped',budget=true,available=true,fail=false,changed=false}){
 let starts=0,checks=0,focus=null,attempts=0,states=0
 const io={now:Date.now,notice(){},close(){},focus(id){focus=id},async open(url){if(url===access.START)starts++;return url},
 async reenter(){attempts++;return true},
 async wait(url){
  if(url===access.CS)return states++&&changed?'active':state
  if(url===access.BUDGET)return budget?'blocked':null
  if(url.startsWith(access.USAGE))return available?'allowance':null
  if(url===access.APP+'/entry'&&(online||(!fail&&checks++>1)))return 'chat'
 }}
 const reject=fail||!budget||!available||!state||changed
 if(reject)await assert.rejects(connect(io))
 else{await connect(io);assert.equal(focus,access.APP+'/entry')}
 assert.equal(starts,Number(!online&&state==='stopped'&&budget&&available&&!changed))
 assert(attempts<=6)
}
;(async()=>{
 for(const s of [{online:true},{state:'active'},{},{budget:false},{available:false},{state:null},{fail:true},{changed:true}])await scenario(s)
 console.log('PASS 8 launcher paths plus account, budget, month, unit and headroom checks')
})().catch(e=>{console.error(e);process.exitCode=1})
