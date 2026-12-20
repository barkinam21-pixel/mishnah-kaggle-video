'use strict'
// Only aggregate booleans and the pinned Codespace state leave the inspected tab.
const SPACE='fluffy-disco-xr9x5v466q99h9qw', OWNER='barkinam21-pixel'
const APP='https://'+SPACE+'-8765.app.github.dev'
const GH='https://github.com', CS=GH+'/codespaces', START=CS+'/'+SPACE
const BUDGET=GH+'/settings/billing/budgets', USAGE=GH+'/settings/billing/usage'
const norm=s=>s.replace(/\s+/g,' ').trim()
function blocked(rows){
 const found=rows.map(norm).filter(r=>/\bCodespaces\b/.test(r))
 return found.length===1 && found[0]==='Account '+OWNER+' · Codespaces $0.00 / $0.00 spent 100% Usage blocked'
}
function enough(body){
 const lines=body.split(/\n/).map(s=>s.trim()).filter(Boolean)
 let used=0, storage=null, seen=new Set()
 for(let i=0;i<lines.length;i++){
  const sku=lines[i]
  if(!/codespaces/i.test(sku))continue
  const m=sku.match(/^Codespaces (?:compute (2|4|8|16|32)-core|storage)$/)
  if(!m||seen.has(sku))return false
  seen.add(sku)
  const qty=lines[i+1]?.match(/^(\d+(?:\.\d+)?) (hr|GB-month)$/)
  if(!qty||qty[2]!== (m[1]?'hr':'GB-month')||!/^\$0(?:\.00)?$/.test(lines[i+4]))return false
  if(![lines[i+2],lines[i+3]].every(v=>/^\$\d+(?:\.\d+)?$/.test(v)))return false
  if(m[1])used+=Number(qty[1])*Number(m[1])
  else storage=Number(qty[1])
 }
 // Retain at least a full four-core hour and room for storage. Unknown rows fail closed.
 return storage!==null && storage<14.8 && seen.size>=2 && used<116
}
function current(text,now=new Date()){
 const month=now.toLocaleDateString('en-US',{month:'short',timeZone:'UTC'})
 const year=now.getUTCFullYear()
 const last=new Date(Date.UTC(year,now.getUTCMonth()+1,0)).getUTCDate()
 // Match the full calendar-month range, not an arbitrary partial or invalid date.
 const periods=text.match(/\bUsage for\s+[^\n.]+\./g)||[]
 return text.includes('Timeframe: Current month') && text.includes('Group by: SKUs') &&
    periods.length===1 && periods[0]===`Usage for ${month} 1 - ${month} ${last}, ${year}.`
}
// Hidden dashboard templates are not evidence of the owner's current state.
function visible(el){
 if(!el||!el.getClientRects().length||getComputedStyle(el).visibility!=='visible')return false
 for(let node=el;node;node=node.parentElement){
  if(node.hidden||node.getAttribute('aria-hidden')==='true'||Number(getComputedStyle(node).opacity)===0)return false
 }
 return true
}
function classify(){
 if(location.origin===APP){
   if(location.pathname!='/home' || !document.querySelector('#send') || !document.querySelector('#connect[hidden]'))return 'pending'
   return document.querySelector('main article,main button')?'chat':'pending'
 }
 if(location.origin!==GH||document.querySelector('meta[name="user-login"]')?.content!==OWNER)return 'pending'
 const url=location.origin+location.pathname
 if(url===BUDGET){
  const rows=[...document.querySelectorAll('tr,[role=row]')].filter(x=>/\bCodespaces\b/.test(norm(x.innerText)))
  return rows.length===1&&visible(rows[0])&&blocked(rows.map(x=>x.innerText))?'blocked':'pending'
 }
 if(url===USAGE){
  const tables=[...document.querySelectorAll('[aria-label="Usage breakdown table (scrollable)"]')]
  return tables.length===1&&visible(tables[0])&&current(document.body.innerText)&&enough(tables[0].innerText)?'allowance':'pending'
 }
 if(url===CS){
  const links=[...document.links].filter(x=>x.href===START)
  if(links.length!==1||!visible(links[0]))return 'pending'
  const a=links[0]
  for(let e=a;e&&e!==document.body;e=e.parentElement){
   const labels=e.innerText.split('\n').map(norm)
   if(!labels.some(x=>x.includes('4-core')) || !visible(e.querySelector('a[href="/'+OWNER+'/mishnah-kaggle-video"]')))continue
   if([...e.querySelectorAll('a[href^="/codespaces/"]')].some(x=>x.href!==START))return 'pending'
   if(labels.includes('Active'))return 'active'
   if(labels.some(x=>/^(Stopped|Shutdown|Shut down|Stopped .+ ago)$/i.test(x)))return 'stopped'
  }
 }
 return 'pending'
}
if(typeof module!=='undefined')module.exports={enough,blocked,current,START,CS,APP,BUDGET,USAGE}
else if(location.protocol==='https:'){
 const api=globalThis.browser||chrome
 api.runtime.onMessage.addListener((msg,source,reply)=>{
   if(source.id!==api.runtime.id||msg!=='status')return
   const status=classify()
   if(status!=='chat'){reply(status);return}
   // An old shell alone isn't sufficient. Check the same-origin service once per probe.
   fetch('/ready',{redirect:'error',cache:'no-store',signal:AbortSignal.timeout(4000)})
     .then(async r=>reply(r.status===200&&r.headers.get('X-Hermes-Ready')==='1'&&await r.text()==='true'?'chat':'pending'))
     .catch(()=>reply('pending'))
   return true
 })
}
