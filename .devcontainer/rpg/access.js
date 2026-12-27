// The engine may display several pages for a single message. Capture each
// pause, including consecutive pages with identical text, in its own object.
let reading, lastPage, captured, recognizer, pendingPreference
let routeGoals=new Set(), routeNeeds=new Set()
let lastSpeaker='קריין'
function speakerIdentity(text) {
    const line=text.trim()
    const prefix=line.match(/^([\p{L}][\p{L} .'-]{0,30})[:：]\s*/u)
    const named=window.$gameMessage?._speakerName || prefix?.[1]
    if (named) return String(named).trim().slice(0,64)
    if (/^[(（]|^\*.*\*$/u.test(line)) return 'מחשבות'
    const face=window.$gameMessage?.faceName?.()
    if (face) return face+' #'+($gameMessage.faceIndex()+1)
    return 'קריין'
}
function refreshSpeaker() {
    find('#speakerName').textContent=lastSpeaker
    find('#speakerVoice').value=preferences.speakers?.[lastSpeaker]||'auto'
}
find('#speakerVoice').onchange=()=>{
    preferences.speakers={...preferences.speakers,[lastSpeaker]:find('#speakerVoice').value}
    localStorage.setItem(prefKey,JSON.stringify(preferences))
}
function speakerVoice(voices) {
    const assigned=preferences.speakers?.[lastSpeaker]
    const female=/^(mira|zira|alice|sara|anna|mary|mother|mom|woman|girl|queen|princess|mrs\.? |ms\.? |אמא|אישה|מלכה|מחשבות)/i.test(lastSpeaker)
    const pick=assigned==='female' || (assigned!=='male' && female)?/Zira/i:/David/i
    return voices.find(v=>pick.test(v.name)) || voices.find(v=>/Microsoft/i.test(v.name)) || voices[0]
}
function puritySensitive(commands) {
    return commands?.some(({code,parameters:p})=>{
        const labels=code===121?$dataSystem.switches:code===122?$dataSystem.variables:null
        if (!labels) return false
        for (let i=p[0];Number.isSafeInteger(i) && i<=p[1] && i<labels.length;i++)
            if (/purity|corrupt|טוהר|שחיתות/iu.test(labels[i]||'')) return true
        return false
    })
}

const choiceContexts=new WeakMap()
// Interpreter lists distinguish separate questions with identical wording.
// Do not store dialogue text or retain finished game events in save data.
const topics=new WeakMap()
const setupEvent=Game_Interpreter.prototype.setup
Game_Interpreter.prototype.setup=function() {
    topics.delete(this)
    return setupEvent.apply(this,arguments)
}
function attemptsFor(interpreter) {
    if (!topics.has(interpreter)) topics.set(interpreter,new Map())
    const recent=topics.get(interpreter)
    const key=[interpreter._mapId,interpreter._eventId,interpreter._index].join('/')
    if (!recent.has(key)) {
        if (recent.size>=40) recent.delete(recent.keys().next().value)
        recent.set(key,[])
    }
    return recent.get(key)
}
const setup=Game_Interpreter.prototype.setupChoices
Game_Interpreter.prototype.setupChoices=function(params) {
    const result=setup.apply(this,arguments)
    const callback=$gameMessage._choiceCallback
    if (typeof callback==='function') {
        choiceContexts.set(callback,{
            choices:params[0].slice(),attempts:attemptsFor(this),
            effects:choiceEffects(this._list,this._index,window.$dataCommonEvents||[])
        })
    }
    return result
}
function decision(labels) {
    const data=choiceContexts.get($gameMessage._choiceCallback)
    const same=data && JSON.stringify(data.choices)===JSON.stringify($gameMessage._choices)
    const branches=same?data.effects:null
    const enabled=branches?.map((branch,i)=>decisionWindow()?.isCommandEnabled(i)?branch:null)
    if (preferences.purity!==false && branches?.some(puritySensitive)) {
        const index=purityChoice(labels,{...preferences,purity:true},enabled,$dataSystem.switches,observe()?.message?.text||'')
        if (index!==null && !data.attempts.includes(index)) return {index,reason:'העדפת Purity מאומתת'}
        return {index:null,reason:'בחירה שמשפיעה על Purity'}
    }
    return decide(labels,preferences,observe()?.message?.text||'',enabled,routeGoals,routeNeeds,data?.attempts)
}
const pageOffsets=new WeakMap()
const choicePages=new WeakMap()
const startInput=Window_Message.prototype.startInput
Window_Message.prototype.startInput=function() {
    const state=this._textState
    const callback=$gameMessage._choiceCallback
    if (state && callback) choicePages.set(callback,state.text.slice(pageOffsets.get(state)||0,state.index))
    return startInput.apply(this,arguments)
}
// Both native engines honor the inline \^ escape by closing a message
// without ever entering startPause. Keep the text on screen for the reader.
// During manual play preserve the game's original timing.
const endText=Window_Message.prototype.onEndOfText
Window_Message.prototype.onEndOfText=function() {
    if (running && this._pauseSkip && this._textState?.text?.trim()) this._pauseSkip=false
    return endText.apply(this,arguments)
}
const startPause=Window_Message.prototype.startPause
Window_Message.prototype.startPause=function() {
    const state=this._textState
    const start=state && pageOffsets.get(state)||0
    captured={window:this,text:state?.text.slice(start,state.index)}
    if (state) pageOffsets.set(state,state.index)
    return startPause.apply(this,arguments)
}
function stopReading() {
    reading?.cancel()
    if (recognizer) {
        const active=recognizer
        recognizer=null
        active.abort()
    }
}
function narrate(text,preview=false) {
    stopReading()
    const clean=text.replace(/\x1b(?:[a-z]+(?:\[\d+\])?|.)/gi,'').replace(/\s+/g,' ').trim()
    if (!preview) {
        lastSpeaker=speakerIdentity(clean)
        refreshSpeaker()
    }
    const language=langFor(clean)
    const synth=window.speechSynthesis
    const voices=synth?.getVoices().filter(v=>v.localService && v.lang.startsWith(language))||[]
    const voice=speakerVoice(voices)
    const rate=Number(preferences.rate)||1
    const duration=Math.max(1800,Math.ceil(Math.max(pace(clean),clean.length*78)/rate))
    const started=Date.now()
    return new Promise(resolve=>{
        let timer, utterance
        const task={cancel:()=>finish('cancel')}
        reading=task
        function finish(outcome) {
            if (reading!==task) return
            clearTimeout(timer)
            reading=null
            if (utterance && outcome!=='spoken') synth.cancel()
            record('reading',{outcome,voice:utterance?.voice?.name,ms:Date.now()-started})
            resolve(outcome!=='cancel')
        }
        function timed() {
            if (reading!==task) return
            clearTimeout(timer)
            if (utterance) {
                utterance.onerror=null
                utterance.onend=null
                synth.cancel()
            }
            if (!preview) status.textContent='זמן לקריאה'
            timer=setTimeout(()=>finish('timed'),duration)
        }
        if (!clean || !voice || preferences.voice===false) return timed()
        if (!preview) status.textContent='הקראה · '+voice.name.split(' - ')[0]
        utterance=new SpeechSynthesisUtterance(clean)
        utterance.voice=voice
        utterance.lang=voice.lang
        utterance.rate=rate
        utterance.onend=()=>{
            clearTimeout(timer)
            timer=setTimeout(()=>finish('spoken'),350)
        }
        utterance.onerror=timed
        timer=setTimeout(()=>{
            if (reading!==task) return
            record('recover',{reason:'speech_timeout'})
            timed()
        },Math.max(20000,duration*3))
        try { synth.speak(utterance) } catch { timed() }
    })
}
window.speechSynthesis?.getVoices()
async function speakPage(s,turn) {
    const win=SceneManager._scene?._messageWindow
    if (!win?.pause || win._waitCount>0 || win.isAnySubWindowActive() || s.message.window_hidden) return
    const page=captured
    const token=$gameMessage._texts
    const text=page?.window===win ? page.text : null
    if (!await narrate(text??s.message.text??'')) return
    if (!running || turn!==epoch || captured!==page || token!==$gameMessage._texts ||
        win!==SceneManager._scene?._messageWindow || !win.pause || win.isAnySubWindowActive() ||
        SceneManager.isSceneChanging() || observe()?.message?.waiting_for!=='ok') return
    // Learn only a destination from a page actually read. Do not retain
    // quotes or attribute a line to a person just because they are a goal.
    const speaker=focusNow?.people?.find(c=>c.name && normalized(c.name)===normalized(lastSpeaker))
    learnClue(missionLedger(memory),text??s.message.text??'',window.$dataMapInfos,speaker?.id,currentHour(facts()))
    // Invoke exactly one normal window update. Do not send an OK to the next prompt.
    const own=Object.getOwnPropertyDescriptor(win,'isTriggered')
    try {
        win.isTriggered=()=>true
        win.updateInput()
    } finally {
        if (own) Object.defineProperty(win,'isTriggered',own)
        else delete win.isTriggered
    }
    memory.steps++
    lastProgress=Date.now()
    record('page',{map:s.map?.id})
}
async function readPrompt(s,choices,turn) {
    const callback=$gameMessage._choiceCallback
    if (lastPage!==callback) {
        const text=[choicePages.get(callback)??s.message?.text,...choices].filter(Boolean).join('. ')
        if (!await narrate(text)) return false
        if (turn!==epoch || !running || callback!==$gameMessage._choiceCallback ||
            JSON.stringify(activeChoice(observe()))!==JSON.stringify(choices) || !decisionWindow()) return false
        lastPage=callback
        lastProgress=Date.now()
    }
    return true
}
const names={talk:'שיחה',quest:'משימה',travel:'מעבר',play:'משחקון',wait:'המתנה',battle:'קרבות'}
const notice=find('#voiceStatus')
function previewPreference(pref) {
    pendingPreference=pref
    notice.textContent=(pref.key==='avoid'?'להימנע · ':'להעדיף · ')+(names[pref.value.slice(1)]||pref.value)
    find('#acceptPref').hidden=false
    find('#cancelPref').hidden=false
    narrate(notice.textContent,true)
}
function discardPreference() {
    stopReading()
    pendingPreference=null
    notice.textContent=''
    find('#acceptPref').hidden=true
    find('#cancelPref').hidden=true
}
find('#acceptPref').onclick=()=>{
    if (!pendingPreference) return
    const {key,value}=pendingPreference
    const opposite=key==='prefer'?'avoid':'prefer'
    const other=find('#'+opposite)
    other.value=(preferences[opposite]||[]).filter(x=>normalized(x)!==normalized(value)).join(' | ')
    other.oninput()
    const field=find('#'+key)
    field.value=[...new Set([...(preferences[key]||[]),value])].join(' | ')
    field.oninput()
    discardPreference()
    notice.textContent='נשמר במשחק הזה'
}
find('#cancelPref').onclick=discardPreference
for (const [code,name] of Object.entries(names)) {
    const btn=document.createElement('button')
    btn.textContent=name
    btn.onclick=()=>previewPreference({key:find('#kind').value,value:'@'+code})
    find('#categories').append(btn)
}
find('#interpret').onclick=()=>{
    const value=find('#instruction').value.trim()
    if (value) previewPreference(instruction(value,find('#kind').value))
}
find('#listen').onclick=async()=>{
    discardPreference()
    const Recognition=window.SpeechRecognition || window.webkitSpeechRecognition
    const lang=find('#language').value
    const unavailable=()=>{notice.textContent='זיהוי מקומי בשפה הזו אינו זמין. אפשר לבחור פעולה בכפתורים.'}
    if (!Recognition?.available || !('processLocally' in Recognition.prototype)) return unavailable()
    try {
        if (await Recognition.available({langs:[lang],processLocally:true})!=='available') return unavailable()
        if (running || find('#settings').hidden) return
        const mic=new Recognition()
        mic.lang=lang
        mic.processLocally=true
        mic.continuous=false
        mic.onresult=e=>{
            if (mic!==recognizer) return
            const heard=e.results[0][0].transcript.trim()
            if (heard) previewPreference(instruction(heard,find('#kind').value))
        }
        mic.onerror=()=>{if (mic===recognizer) unavailable()}
        mic.onend=()=>{if (mic===recognizer) recognizer=null}
        recognizer=mic
        mic.start()
        notice.textContent='מקשיב לפקודה אחת'
        find('#cancelPref').hidden=false
    } catch { unavailable() }
}
for (const key of ['voice','auto','purity','rate']) {
    const input=find('#'+key)
    if (key==='rate') input.value=preferences.rate||1
    else input.checked=preferences[key]!==false
    input.onchange=()=>{
        preferences[key]=key==='rate'?Number(input.value):input.checked
        localStorage.setItem(prefKey,JSON.stringify(preferences))
    }
}
