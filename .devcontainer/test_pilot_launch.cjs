// Exercise the actual embedded scripts without an account or network.
const vm=require('node:vm'),assert=require('node:assert/strict')
const {WAKE,WORKER,HTML}=JSON.parse(require('child_process').execFileSync('python3',['-c','import pilot_chat as p,json; print(json.dumps({k:getattr(p,k) for k in ("WAKE","WORKER","HTML")}))']))
const code=WAKE.split('<script>')[1].split('</script>')[0]
const ready=()=>new Response('true',{headers:{'X-Hermes-Ready':'1'}})
const pause=()=>new Promise(setImmediate)
async function test(){
 let events=[],els={},tick,sessionStorage={}
 function start(search,fetch){
   const child={opener:123,location:{replace:url=>events.push(url)}}
   const ctx={URLSearchParams,document:{querySelector:k=>els[k]??={},addEventListener(){}},navigator:{onLine:true},
    location:{search,replace:v=>events.push(v),reload:()=>events.push('reload')},AbortController,
    setTimeout:(fn,t)=>{if(t===1500)tick=fn},clearTimeout(){},sessionStorage,
    window:{addEventListener(){},open:()=>child},fetch}
   vm.runInNewContext(code,ctx)
   return {child,ctx}
 }
 let {child}=start('',async()=>new Response(null,{status:503}))
 await pause()
 assert.equal(events.length,0)
 els['#start'].onclick()
 assert.equal(child.opener,123)
 assert.deepEqual(events,['/home?joining'])
 events=[]
 let {ctx}=start('?joining',async()=>new Response('<html>GitHub</html>'))
 await pause()
 assert.equal(events.length,0)
 ctx.fetch=ready
 await tick()
 assert.deepEqual(events,['/home'])
 events=[]
 for(let n=0;n<2;n++){
  start('',async()=>({type:'opaqueredirect'}))
  await pause()
 }
 assert.deepEqual(events,['/entry'])
 let listener
 const origin='https://example.test'
 const worker={self:{location:{origin},addEventListener:(k,fn)=>{if(k==='fetch')listener=fn}},URL,Response,AbortController,setTimeout,clearTimeout,fetch:()=>{throw Error('offline')}}
 vm.runInNewContext(WORKER,worker)
 async function hit(path,mode='navigate'){
   let reply
   listener({request:{method:'GET',mode,url:origin+path},respondWith:r=>reply=r})
   return reply
 }
 for(let path of ['/jobs','/sw.js','/memory','/files/x','/ready'])assert.equal(await hit(path),undefined)
 assert.equal(await hit('/home','cors'),undefined)
 for(let path of ['/home','/home?joining','/','/entry'])assert.equal(await (await hit(path)).text(),WAKE)
 worker.fetch=()=>({type:'opaqueredirect'})
 assert.equal((await hit('/home')).type,'opaqueredirect')
 assert.equal((await hit('/entry')).type,'opaqueredirect')
 for(let status of [401,403,404,503]){
  worker.fetch=async()=>new Response('provider',{status})
  assert.equal(await (await hit('/entry')).text(),[401,403].includes(status)?'provider':WAKE)
 }
 worker.fetch=()=>new Response('chat',{headers:{'X-Hermes-Page':'1'}})
 assert.equal(await (await hit('/home')).text(),'chat')
 const sent=[]
 const t={checkpointDrafts(){},csrf:'old',chat:'a',attempted:new Map(),newId:()=>'uuid',refresh:async()=>{t.csrf='fresh'},timedFetch:async(u,o)=>{
  sent.push(o);return sent.length===1?{status:403}:Response.json({id:'42'})
 }}
 vm.runInNewContext(HTML.slice(HTML.indexOf('async function submitOnce'),HTML.indexOf('async function refresh')),t)
 assert.equal((await t.submitOnce('a','hello')).id,'42')
 assert.equal(sent.length,2)
 assert.equal(sent[0].body,sent[1].body)
 assert.equal(sent[1].headers['X-Pilot-CSRF'],'fresh')
 console.log('In-place retry without starting resources, delayed startup, login loop guard, SW routes, stale-session replay passed')
}
test()
