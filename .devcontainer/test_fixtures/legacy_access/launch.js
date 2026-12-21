'use strict'
async function connect(io){
 const {open,wait,focus,notice,close,now,wallNow=now}=io
 const dashboards=[]
 let editor,ready=false,retain
 try{
   const chat=await open(APP+'/entry')
   if(await wait(chat,['chat'],5500)){await focus(chat);ready=true;return}
   notice('בודק את מצב סביבת העבודה…')
   const meta=await open(CS);dashboards.push(meta)
   const state=await wait(meta,['active','stopped'],12000)
   if(!state){retain=meta;await focus(meta);throw Error('לא ניתן לאמת את סביבת העבודה. ייתכן שנדרשת כניסה לחשבון GitHub.')}
   if(state==='stopped'){
     notice('השרת כבוי. בודק את חסימת החיובים ואת יתרת השימוש לפני ההפעלה…')
     const start=now(),wallStart=wallNow()
     const budget=await open(BUDGET);dashboards.push(budget)
     const usage=await open(USAGE+'?period=3&group=2');dashboards.push(usage)
     const [block,free]=await Promise.all([wait(budget,['blocked'],16000),wait(usage,['allowance'],16000)])
     // Another client may have started the existing space while we checked billing.
     if(await wait(chat,['chat'],1000)){await focus(chat);ready=true;return}
     // Use a fresh portal document: the first dashboard may still show a cached stopped state.
     const freshMeta=await open(CS);dashboards.push(freshMeta)
     const latest=await wait(freshMeta,['active','stopped'],12000)
     if(latest==='stopped'){
       if(!block){retain=budget;await focus(budget);throw Error('חסימת חיובים לא אומתה. השרת לא הופעל. בדוק את מסך התקציב ונסה שוב.')}
       if(!free){retain=usage;await focus(usage);throw Error('יתרת שימוש לא אומתה. השרת לא הופעל. בדוק את מסך השימוש ונסה שוב.')}
       // A clock correction or suspended browser must not extend an approval's lifetime.
       const ages=[now()-start,wallNow()-wallStart]
       if(!ages.every(age=>Number.isFinite(age)&&age>=0&&age<=35000))throw Error('בדיקת התקציב התיישנה. השרת לא הופעל. נסה שוב.')
       // The extension cannot attest Go settings, private forwarding or rollback.
       if(!io.ownerStart)throw Error('חסרים אימות המנוי, פרטיות הפורט ויכולת השחזור. לא נשלחה בקשת הפעלה.')
       editor=await io.ownerStart()
     }else if(latest!=='active'){retain=freshMeta;await focus(freshMeta);throw Error('מצב השרת לא אומת מחדש. ההפעלה נעצרה.')}
   }
   notice('ממתין לחיבור פרטי מאובטח…')
   for(const delay of [5000,9000,14000,20000,25000,26000]){
     if(await wait(chat,['chat'],delay)){
       await focus(chat);ready=true
       return
     }
     if(delay!==26000 && !await io.reenter(chat))break
   }
   await focus(chat)
   throw Error('החיבור עדיין לא הושלם. אפשר להשלים כניסה ב־GitHub ולחזור לשיחה.')
 }finally{
   if(editor&&ready)await close(editor)
   for(const tab of dashboards)if(tab!==retain)await close(tab)
   if(ready)notice('השיחה נפתחה.')
 }
}
async function reenterTab(api,id,touched){
 const tab=await api.tabs.get(id)
 // The app may already have replaced /entry with /home before readiness.
 // Continue bounded passive probes there; never reload a home page or draft.
 if([APP+'/home',APP+'/home/',APP+'/home?joining'].includes(tab.url))return true
 if(tab.active||touched.has(id))return false
 if(!tab.url)return true
 if(tab.url!==APP+'/entry')return false
 if(tab.status==='loading')return true
 await api.tabs.reload(id);return true
}
if(typeof module!=='undefined')module.exports=connect
else{
 const api=globalThis.browser||chrome, info=document.getElementById('info'),again=document.getElementById('again')
 const notice=s=>{info.textContent=s}
 document.getElementById('direct').href=APP+'/entry'
 const made=new Map(),touched=new Set()
 api.tabs.onActivated.addListener(({tabId})=>touched.add(tabId))
 const io={
   now:()=>performance.now(),wallNow:Date.now,notice,
   async open(url){const tab=await api.tabs.create({url,active:false});made.set(tab.id,url);return tab.id},
   async wait(id,options,ms){
     const end=performance.now()+ms
     while(performance.now()<end){
       let timer
       try{
         // A disconnected content script must not stall the launcher or return stale approval.
         const remaining=end-performance.now()
         if(remaining<=0)break
         const value=await Promise.race([
           new Promise(r=>{timer=setTimeout(r,Math.min(4500,remaining))}),
           api.tabs.sendMessage(id,'status')
         ])
         if(performance.now()<end&&options.includes(value))return value
       }catch{}finally{clearTimeout(timer)}
       const remaining=end-performance.now()
       if(remaining>0)await new Promise(r=>setTimeout(r,Math.min(450,remaining)))
     }
   },
   async focus(id){await api.tabs.update(id,{active:true})},
   reenter:id=>reenterTab(api,id,touched),
   async close(id){
     try{
       const tab=await api.tabs.get(id)
       if(tab.active||touched.has(id))return
       if(tab.url?.split('?')[0]!==made.get(id)?.split('?')[0])return
       await api.tabs.remove(id)
     }catch{}
   }
 }
 async function run(){
   again.hidden=true
   try{await navigator.locks.request('hermes-access',{ifAvailable:true},async lock=>{
     if(!lock)throw Error('כבר מתבצעת בדיקת חיבור.')
     await connect(io)
     window.close()
   })}catch(e){notice(/^[א-ת]/.test(e.message)?e.message:'החיבור לא הושלם. לא נשלחה בקשת הפעלה נוספת.');again.hidden=false}
 }
 again.onclick=run
 run()
}
