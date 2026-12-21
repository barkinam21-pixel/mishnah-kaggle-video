'use strict'
const el = id => document.getElementById(id)
const statusLine=el('status'), thread=el('thread'), run=el('run'), report=el('report')
let busy=false
async function openChat(submit=false){
  if(busy||document.hidden)return
  busy=true
  run.hidden=true
  report.hidden=true
  const controller=new AbortController()
  const timeout=setTimeout(()=>controller.abort(),10000)
  try {
    if(submit)statusLine.textContent='שומר בזיכרון, מחשב ובודק את התוצאות…'
    const result=await fetch(submit?'/run':'/history',{
      method:submit?'POST':'GET',headers:{'X-Hermes-Demo':'1'},
      cache:'no-store',redirect:'manual',signal:controller.signal
    })
    if(result.type==='opaqueredirect'||[401,403].includes(result.status)){
      statusLine.textContent='החיבור הפרטי פג. לאחר הזדהות נחזור לשיחה.'
      if(Date.now()-Number(sessionStorage.lastReturn||0)>90000){
        sessionStorage.lastReturn=Date.now()
        location.replace('/')
        return
      }
      run.textContent='חזרה לכניסה הפרטית'
      run.onclick=()=>location.replace('/')
      run.hidden=false
      return
    }
    if(!result.ok)throw Error()
    const rows=await result.json()
    if(!Array.isArray(rows))throw Error()
    delete sessionStorage.lastReturn
    thread.replaceChildren()
    const prompts=['זכור ששם הפרויקט הוא אופק.','כמה יחידות יש בארבע קבוצות של 135 ועוד 27 בכל קבוצה?','איזה שם שמרת בזיכרון?']
    rows.forEach(([,answer],index)=>{
      const item=document.createElement('article'),ask=document.createElement('p')
      ask.textContent=prompts[index]
      const reply=document.createElement('p'),label=document.createElement('strong')
      label.textContent='Hermes'
      const text=document.createElement('bdi')
      text.dir=index===1?'ltr':'rtl'
      text.textContent=index===0?answer.split(' לביטול')[0]:answer
      reply.append(label,text)
      item.append(ask,reply)
      thread.append(item)
    })
    if(rows.length){
      statusLine.textContent=submit?'כל שלושת השלבים הושלמו ונשמרו.':'השיחה נשמרה. כל שלושת השלבים הושלמו.'
      report.hidden=false
    }else{
      statusLine.textContent='הדוגמה מוכנה. אין צורך להקליד דבר.'
      run.textContent='הפעלת הדוגמה'
      run.onclick=()=>openChat(true)
      run.hidden=false
    }
  }catch{
    statusLine.textContent='החיבור נקטע. נבדוק מה נשמר בלי לשלוח שוב.'
    run.textContent='בדיקת השיחה'
    run.onclick=()=>openChat()
    run.hidden=false
  }finally{clearTimeout(timeout);busy=false}
}
window.addEventListener('online',()=>openChat())
document.addEventListener('visibilitychange',()=>{if(!document.hidden)openChat()})
openChat()
