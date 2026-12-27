// The verified game plugin runs unchanged. Its WebSocket constructor is scoped
// to this closure, so observations and commands never open a network socket.
// MV exposes this guard on SceneManager, MZ 1.7 exposes it on the scene.
// The bridge checks it before freezing. During a load the new scene does
// not yet have its message window and calling Scene_Map.isBusy would crash.
if (Utils.RPGMAKER_NAME==='MZ' && typeof SceneManager.isCurrentSceneStarted!=='function') {
    SceneManager.isCurrentSceneStarted=()=>SceneManager._scene?.isStarted?.()===true
}
let pipe, seq = 0, pending = null, epoch = 0, running = false, busy = false
const sleep = ms => new Promise(resolve => setTimeout(resolve, ms))
class LocalPipe {
    constructor() {
        pipe = this
        this.readyState = 0
        setTimeout(() => this.open(), 0)
    }
    open() {
        if (running && pipe===this && this.readyState===0 && this.onopen) {
            this.readyState=1
            this.onopen()
        }
    }
    send(text) {
        const packet = JSON.parse(text)
        if (packet.t === 'reply' && pending && pending.id === packet.id)
            pending.done(packet.result)
    }
    close() {
        this.readyState = 3
        pending?.done(null)
        this.onclose?.()
    }
}

function call(action, args = {}) {
    if (!running || pipe?.readyState !== 1 || pending) return Promise.resolve(null)
    return new Promise(resolve => {
        const id = ++seq
        const timer = setTimeout(() => {
            record('replan',{reason:'bridge_timeout'})
            pipe.close()
        }, 18000)
        pending = {id, done(result) {
            clearTimeout(timer)
            pending = null
            resolve(result)
        }}
        pipe.onmessage({data:JSON.stringify({t:'cmd', id, action, args:{timeout_ms:14000, ...args}})})
    })
}

const marker = 'hermes-rpg-save-v1'
const prefKey = 'hermes-rpg-preferences-v1'
function loadPreferences() {
    try {
        const prefs=JSON.parse(localStorage.getItem(prefKey))
        if (!prefs || typeof prefs!=='object' || Array.isArray(prefs)) return {}
        for (const key of ['prefer','avoid'])
            if (!Array.isArray(prefs[key]) || !prefs[key].every(s=>typeof s==='string')) prefs[key]=[]
        if (![0.7,1,1.3].includes(prefs.rate)) prefs.rate=1
        return prefs
    } catch { return {} }
}
const preferences=loadPreferences()
let memory = {maps:{}, visits:{}, map:null, from:null, slot:0, steps:0}
let saving=false, settling=0
let lastSave = 0, loaded = false, lastScene, lastMap, lastFacts, lastProgressToken
let recoveries = 0, pendingTarget
function remember(entry) {
    const decisions = memory.decisions ||= []
    decisions.push({...entry, at:Date.now()})
    if (decisions.length > 60) decisions.splice(0, decisions.length - 60)
}
function facts() {
    return {
        actors:$gameParty.members().map(actor=>actor.actorId()),
        flags:Object.fromEntries($gameSwitches._data.flatMap((v,i)=>v ? [[i,true]] : [])),
        vars:Object.fromEntries($gameVariables._data.flatMap((v,i)=>Number.isFinite(v) && v ? [[i,v]] : [])),
        items:{...$gameParty._items},self:{...$gameSelfSwitches._data}
    }
}
function observeProgress(map) {
    const state=facts()
    const token=JSON.stringify(state)
    if (lastProgressToken && token!==lastProgressToken && progressed(lastFacts,state,memory.tasks)) {
        const changes={}
        for (const key of ['flags','items','vars','self','actors']) {
            const old=lastFacts[key]||{}, now=state[key]
            const ids=[...new Set([...Object.keys(old),...Object.keys(now)])]
            changes[key]=ids.filter(id=>old[id]!==now[id]).slice(0,40)
        }
        record('progress',{map,...changes})
        memory.failed={}
        memory.transient=false
        memory.edges={}
        for (const key of Object.keys(memory.visits)) if (key.endsWith('/door')) delete memory.visits[key]
        recoveries=0
    }
    lastFacts=state
    lastProgressToken=token
    return state
}
const log = []
function record(event, fields = {}) {
    if (event==='decision' || event==='transfer') remember({event,...fields})
    log.push({event,...fields})
    if (log.length > 200) log.shift()
}
const scales=[100,85,70]
if (!scales.includes(preferences.zoom)) preferences.zoom=100
fitGame(Graphics,()=>[(window.innerWidth-2)*preferences.zoom/100,(window.innerHeight-2)*preferences.zoom/100])
const panel = document.createElement('section')
panel.dir = 'rtl'
panel.lang = 'he'
panel.style.cssText = 'position:fixed;inset:4px 4px auto auto;z-index:2147483647;color:white;background:#102135ef;border-radius:14px;padding:7px;font:16px Arial;max-width:calc(100vw - 22px)'
panel.innerHTML = '<div style="display:flex;align-items:center;gap:8px"><button id="toggle"></button><span role="status"></span><button id="prefs" aria-expanded="false">בחירות</button></div>' +
    '<div id="suggestions" hidden></div>' +
    '<div id="settings" hidden><button id="scale" aria-label="שינוי גודל המשחק"></button><div id="missionInfo"></div><label><input type="checkbox" id="voice"> הקראה מקומית</label> ' +
    '<label>קול לדובר <select id="speakerVoice"><option value="auto">אוטומטי</option><option value="female">Zira</option><option value="male">David</option></select></label> <span id="speakerName"></span><br>' +
    '<label><input type="checkbox" id="purity"> שמירה על Purity</label> ' +
    '<label>קצב <select id="rate"><option value="0.7">איטי</option><option value="1">רגיל</option><option value="1.3">מהיר</option></select></label> ' +
    '<label><input type="checkbox" id="auto"> בחירות שגרתיות אוטומטיות</label><br>' +
    '<select id="kind" aria-label="סוג העדפה"><option value="prefer">להעדיף</option><option value="avoid">להימנע</option></select>' +
    '<select id="language" aria-label="שפת דיבור"><option value="he-IL">עברית</option><option value="en-US">English</option></select>' +
    '<label>הוראה <input id="instruction" dir="auto" maxlength="160" placeholder="למשל להעדיף משימות"></label>' +
    '<button id="interpret">פירוש ההוראה</button><button id="listen" >דיבור</button><div id="categories"></div><span id="voiceStatus" role="status"></span>' +
    '<button id="acceptPref" hidden>שמירה</button><button id="cancelPref" hidden>ביטול</button>' +
    '<p>אפשר גם להפריד אפשרויות מדויקות בסימן |.</p>' +
    '<label>להעדיף <input id="prefer" dir="auto" maxlength="300"></label> ' +
    '<label>להימנע <input id="avoid" dir="auto" maxlength="300"></label>' +
    '<p>בהחלטה משמעותית הסוכן מחכה לך.</p><div id="details"></div></div>'
panel.style.maxHeight='88vh'
panel.style.overflow='auto'
const styles=document.createElement('style')
panel.id='hermesRPGControls'
styles.textContent='#hermesRPGControls :is(button,select,input){min-height:46px;font: bold 17px Arial;margin:3px;padding:8px;border-radius:10px} #hermesRPGControls input[type=checkbox]{width:24px;vertical-align:middle}'
styles.textContent+='#hermesRPGControls{box-sizing:border-box;overflow-wrap:anywhere} #hermesRPGControls>div:first-child{flex-wrap:wrap} #hermesRPGControls :is(input,button,select){max-width:100%;box-sizing:border-box} @media(max-height:650px){#hermesRPGControls{padding:3px!important;font-size:14px!important} #hermesRPGControls>div:first-child button{min-height:36px!important;font-size:15px!important;padding:4px 9px!important}}'
panel.append(styles)
for (const control of panel.querySelectorAll('button,input')) {
    control.style.cssText = 'font:bold 17px Arial;padding:8px 14px;min-height:44px;border-radius:10px;border:2px solid #8df;color:#123;background:#dcf4ff;cursor:pointer'
}
const find = selector => panel.querySelector(selector)
const button = find('#toggle')
const status = find('[role=status]')
document.body.append(panel)
const scaleButton=find('#scale')
function scaleLabel() {scaleButton.textContent='גודל המשחק · '+preferences.zoom+'%'}
scaleLabel()
scaleButton.onclick=()=>{
    preferences.zoom=scales[(scales.indexOf(preferences.zoom)+1)%scales.length]
    localStorage.setItem(prefKey,JSON.stringify(preferences))
    scaleLabel()
    Graphics._updateAllElements?.()
}
// ACCESS_MODULE
for (const event of ['pointerdown','mousedown','touchstart','keydown','keyup','click'])
    panel.addEventListener(event, e => e.stopPropagation())
for (const key of ['prefer','avoid']) {
    const input = find('#'+key)
    input.value = (preferences[key] || []).join(' | ')
    input.oninput = () => {
        preferences[key] = input.value.split('|').map(s=>s.trim()).filter(Boolean)
        localStorage.setItem(prefKey,JSON.stringify(preferences))
    }
}
find('#prefs').onclick = () => {
    const box = find('#settings')
    box.hidden = !box.hidden
    discardPreference()
    find('#prefs').setAttribute('aria-expanded',String(!box.hidden))
    refreshSpeaker()
    if (!box.hidden && running) pause('עריכת העדפות')
    if (!box.hidden && window.$gameMap && window.$gameParty && window.$gameSwitches) {
        const l=missionLedger(memory)
        const names=focusNow?.goals?.map(i=>window.$dataMapInfos?.[i]?.name).filter(Boolean).slice(0,3)||[]
        const objective=focusNow?.mission==='phone'?'איסוף הטלפון':focusNow?.waitFor?'ממתין לשעה מתאימה':
            names.join(' / ') || 'איתור תנאי המשימה'
        const person=focusNow?.people?.find(c=>c.id===focusNow.contact)
        const details=person ? ' · '+person.name+' · ♥ '+person.hearts+' · '+person.note : ''
        find('#missionInfo').textContent='יעד נוכחי · '+objective+details+' · שינויים מאומתים במשימות '+l.milestones+
            ' · מתוכם יעדים שהושלמו ביומן '+l.objectives+' · החלפות יעד '+l.rotations+' · פעולות ללא שינוי '+l.noEffect
        const items = $gameParty.allItems().map(it=>it.name+' × '+$gameParty.numItems(it))
        const flags = $dataSystem.switches.filter((label,id) => label && $gameSwitches.value(id))
        const pos = [$gameMap.mapId(),$gamePlayer.x,$gamePlayer.y].join(' / ')
        find('#details').textContent = 'מפה ומיקום '+pos+' · חפצים '+(items.join(', ') || '—')+
            ' · יעדים מותנים במפות '+([...new Set(Object.values(memory.tasks||{}).map(t=>t.map))].join(', ')||'—')+
            ' · תנאים פעילים '+(flags.slice(-10).join(', ') || '—')+' · צעדים '+memory.steps
    }
}
button.onclick = () => {
    if (running) {
        pause('נעצר')
        if (memory.position) savePausedPosition(epoch)
    }
    else {
        discardPreference()
        find('#suggestions').hidden=true
        running = true
        pipe?.open()
        epoch++
        find('#settings').hidden = true
        find('#prefs').setAttribute('aria-expanded','false')
        status.textContent = 'מתחבר למשחק'
        button.textContent = 'השהיה'
        stuck = 0
        lastProgress = Date.now()
        record('resume')
    }
}
function pause(message) {
    stopReading()
    epoch++
    singleChoice=null
    running = false
    status.textContent = message
    button.textContent = 'המשך'
    if (pipe?.readyState === 1) pipe.close()
    record('pause', {message})
}

function observe() {
    if (Utils.RPGMAKER_NAME==='MZ' && !SceneManager.isCurrentSceneStarted()) return null
    return window.__MV_AI_BRIDGE__?.state()
}
// Plugin command windows do not expose event branches. Relay a deliberate
// choice to the live native window without interpreting third-party scripts.
const ambiguousMenu=Symbol('ambiguous')
function mapCommand() {
    const scene=SceneManager._scene
    if (!(scene instanceof Scene_Map) || SceneManager.isSceneChanging()) return null
    const children=new Set([...(scene._windowLayer?.children||[]),...(scene.children||[])])
    const candidates=[...children].filter(w=>w instanceof Window_Command &&
        w!==scene._choiceListWindow && w!==scene._messageWindow?._choiceWindow &&
        w.active && w.visible && w.isOpen() && w._list?.length && w.isOkEnabled())
    return candidates.length>1 ? ambiguousMenu : candidates[0] || null
}
function offerMenu(win) {
    pause('תפריט של תוסף · בחירה חד־פעמית')
    const turn=epoch
    const box=find('#suggestions')
    box.replaceChildren()
    box.hidden=false
    let used=false
    for (const [index,entry] of win._list.slice(0,60).entries()) {
        if (!entry?.name || !win.isCommandEnabled(index)) continue
        const {name,symbol,ext}=entry
        const handler=win._handlers?.[symbol]||win._handlers?.ok
        if (typeof handler!=='function') continue
        const valid=()=>mapCommand()===win && win._list[index]===entry && entry.name===name &&
            entry.symbol===symbol && entry.ext===ext && win.isCommandEnabled(index) &&
            (win._handlers?.[symbol]||win._handlers?.ok)===handler
        const item=document.createElement('button')
        item.textContent=name
        item.onclick=()=>{
            if (running || epoch!==turn || used) return
            used=true
            box.hidden=true
            status.textContent='התפריט השתנה. לחצו המשך לבדיקה חוזרת.'
            if (!valid()) return
            win.select(index)
            if (!valid() || win.index()!==index || !win.isCurrentItemEnabled()) return
            win.processOk()
            record('menu',{index})
            if (mapCommand()!==win && !running && epoch===turn) button.click()
            else status.textContent='הבחירה נשלחה. לחצו המשך לבדיקה חוזרת.'
        }
        box.append(item)
    }
    if (!box.childElementCount) status.textContent='בחרו בתפריט המשחק ולחצו המשך'
}
function stable(s) {
    return s?.scene === 'map' && s.settled && s.map && s.player && !s.message && !s.choices && !mapCommand()
}
function activeChoice(s) {
    return s?.message?.waiting_for === 'choice' ? s.message.choices : s?.choices?.items
}
// A one-time decision expires with its exact in-game prompt. Never add a
// blanket 'yes' preference when someone picks one quest's response.
let singleChoice=null
function offer(choices) {
    pause(decision(choices).reason+' · בחירה חד־פעמית')
    const box=find('#suggestions')
    const callback=$gameMessage._choiceCallback
    box.replaceChildren()
    box.hidden=false
    for (const [index,option] of choices.entries()) {
        if (!decisionWindow()?.isCommandEnabled(index)) continue
        const item=document.createElement('button')
        const branch=choiceContexts.get(callback)?.effects?.[index]
        const detail=branch && !safeBranch(branch)?explain(summary(branch)):''
        item.textContent=detail ? option+' · '+detail : option
        item.style.cssText='min-height:46px;padding:10px;font:bold 17px Arial;border-radius:12px;margin:4px'
        item.onclick=()=>{
            if (!callback || callback!==$gameMessage._choiceCallback || !decisionWindow() ||
                JSON.stringify(activeChoice(observe()))!==JSON.stringify(choices)) {
                box.hidden=true
                status.textContent='הבחירה השתנתה. לחצו המשך לבדיקה חוזרת.'
                return
            }
            lastPage=callback
            singleChoice={callback,index,labels:JSON.stringify(choices)}
            button.click()
        }
        box.append(item)
    }
    if (!box.childElementCount) status.textContent='נדרשת בחירה במשחק ואז המשך'
}
function choiceIndex(choices) {
    if (singleChoice && singleChoice.callback===$gameMessage._choiceCallback &&
        singleChoice.labels===JSON.stringify(choices))
        return singleChoice.index
    return decision(choices).index
}
function decisionWindow() {
    const scene=SceneManager._scene
    const win=scene?._choiceListWindow || scene?._messageWindow?._choiceWindow
    return win?.active && win.isOpen() && win.visible && !SceneManager.isSceneChanging() ? win : null
}
// The bridge's virtual OK tap can expire between two frames on a slow PC.
// Retry only on the very same live prompt and use the engine's own OK handler.
function confirmChoice(win,callback,choices,index) {
    if (!win || !callback || callback!==$gameMessage._choiceCallback || win!==decisionWindow() ||
        JSON.stringify(activeChoice(observe()))!==JSON.stringify(choices) ||
        index!==choiceIndex(choices) || win.maxItems()!==choices.length ||
        !win.isCommandEnabled(index)) return false
    win.select(index)
    if (win.index()!==index || !win.isCurrentItemEnabled()) return false
    win.processOk()
    return true
}
function inventory() {
    return $gameParty.allItems().map(item => [item.id, $gameParty.numItems(item)])
}

// A pause may land between the most recent checkpoint and a completed
// walking leg. Record that position before permitting another agent command.
async function savePausedPosition(turn) {
    settling=turn
    try {
        const deadline=Date.now()+4500
        // Disconnect immediately, let the current physical step or reward
        // animation finish, and never issue an input while waiting.
        while (turn===epoch && !running && Date.now()<deadline) {
            const s=observe()
            if (!s || s.scene!=='map' || s.map?.id!==memory.map || s.message || s.choices || mapCommand()) return
            if (!saving && !pending && !window.__MV_AI_BRIDGE__?.job() && stable(s) && $gamePlayer.canMove()) {
                if (!$gameSystem.isSaveEnabled() ||
                    (s.player.x===memory.position[1] && s.player.y===memory.position[2] &&
                     !progressed(memory.facts,facts(),memory.tasks) &&
                     memory.evidence===evidenceKey(objectiveEvidence(facts(),$dataSystem,$gameSystem)))) {
                    status.textContent='נעצר'
                    return
                }
                status.textContent='נעצר · שומר מיקום'
                await checkpoint(s)
                if (turn===epoch) status.textContent='נעצר · המיקום נשמר'
                return
            }
            status.textContent='נעצר · ממתין לנקודת שמירה'
            await sleep(150)
        }
        if (turn===epoch) status.textContent='נעצר · השמירה האחרונה נשמרה'
    } catch {
        record('error',{kind:'pause_save'})
        if (turn===epoch) status.textContent='נעצר · לא ניתן לשמור את המיקום החדש'
    } finally {
        if (settling===turn) settling=0
    }
}
async function checkpoint(s) {
    if (saving || !$gameSystem.isSaveEnabled() || !stable(observe())) return
    saving=true
    try { await writeCheckpoint(s) }
    finally { saving=false }
}
async function writeCheckpoint(s) {
    const slot = memory.slot === 1 ? 2 : 1
    $gameSystem.onBeforeSave()
    // MZ serializes immediately but finishes the write asynchronously.
    // A parallel map event can change the state before that promise resolves.
    const snapshot = {slot, items:inventory(), facts:facts(), version:$dataSystem.versionId,
        evidence:evidenceKey(objectiveEvidence(facts(),$dataSystem,$gameSystem)),
        position:[$gameMap.mapId(),$gamePlayer.x,$gamePlayer.y]}
    const result = await DataManager.saveGame(slot)
    if (result === false) throw Error('save')
    const previous=localStorage.getItem(marker)
    if (previous && memory.slot) localStorage.setItem(marker+'-previous',previous)
    Object.assign(memory,snapshot)
    localStorage.setItem(marker, JSON.stringify(memory))
    lastSave = Date.now()
    record('save',{slot, map:s.map.id, steps:memory.steps, items:snapshot.items})
}

async function restore(saved) {
    if (![1,2].includes(saved.slot) || saved.version !== $dataSystem.versionId) throw Error('version')
    const ok = await DataManager.loadGame(saved.slot)
    if (ok === false) throw Error('load')
    if (saved.position && JSON.stringify(saved.position)!==JSON.stringify([$gameMap.mapId(),$gamePlayer.x,$gamePlayer.y])) throw Error('position')
    if (JSON.stringify(saved.items)!==JSON.stringify(inventory())) throw Error('inventory')
    const loadedFacts=facts()
    if (!saved.facts?.actors) delete loadedFacts.actors
    if (saved.facts && JSON.stringify(saved.facts)!==JSON.stringify(loadedFacts)) throw Error('snapshot')
    memory = saved
    // Re-evaluate physical reachability after restoring player/follower positions.
    memory.failed={}
    lastFacts=facts()
    lastProgressToken=JSON.stringify(lastFacts)
    lastSave = Date.now()
    SceneManager.goto(Scene_Map)
    $gameSystem.onAfterLoad()
    record('load',{slot:saved.slot, map:$gameMap.mapId(), steps:saved.steps, items:inventory()})
}

let stuck = 0, lastProgress = Date.now(), previousCommand
function failed(map,target,reason) {
    const key=map+'/'+target.id+'/'+target.key
    const failures=memory.failed ||= {}
    const permanent=reason==='unreachable' || reason==='unreachable_with_avoidance'
    failures[key]=permanent ? 2 : (failures[key]||0)+1
    if (!permanent) memory.transient=true
    record('replan',{map,id:target.id,reason})
}
function routeEvents(events) {
    return events.flatMap(event=>{
        const ev=$gameMap.event(event.id)
        if (!ev || ev._erased || !ev.event()) return []
        return [{event,pages:ev.event().pages,index:ev._pageIndex}]
    })
}
// The bridge avoids encounters. Other touch exits can also intercept a route.
// In that case constrain one straight leg at a time, then observe the map again.
function approach(target,events,raw,turn,id) {
    const goal=events.find(e=>e.id===target.id)
    return travelLeg($gameMap,$gamePlayer,goal,raw,async()=>{
        await sleep(0)
        return turn===epoch && $gameMap.mapId()===id && stable(observe())
    })
}

function currentMission(state,raw) {
    const system=window.$gameSystem, infos=window.$dataMapInfos||[]
    const flags=window.$dataSystem?.switches||[]
    const phone=flags.findIndex(s=>/^phone collected$/i.test(s))
    const needPhone=phone>0 && !state.flags[phone]
    const relations=needPhone?[]:system?._relationshipData
    let texts=[]
    try { texts=readMissions(system,window.$dataQuests,[],state.vars,state.flags) }
    catch { record('replan',{reason:'journal_format'}) }
    const people=contacts(relations,state)
    const active=name=>state.flags[flags.indexOf(name)]
    const map=$gameMap.mapId(), clock=currentHour(state)
    const ledger=missionLedger(memory)
    const focus={optional:missionRoute([],infos).optional,cues:new Set(),people,explore:phone>0 || texts.length>0}
    focus.rules=pageRules
    focus.storyPath=storyPath
    focus.story=new Set($dataSystem.variables.flatMap((name,i)=>/\b(?:story|quest|prog|mission|progress)\b/i.test(name)?[i]:[]))
    const proof=objectiveEvidence(state,$dataSystem,system)
    focus.stage=taskId(JSON.stringify([needPhone,proof,texts,clock,people.map(c=>[c.id,c.level])]))
    focus.mission=needPhone?'phone':''
    if (needPhone) {
        const goal='flag/'+phone
        const sources=indexData.filter(e=>e.pages.findLast(p=>p.gates.every(g=>passed(g,state)))?.gives?.includes(goal))
        if (sources.length) focus.goals=[...new Set(sources.map(e=>e.map))]
        for (const e of sources) if (e.map===$gameMap.mapId()) focus.cues.add(e.id)
    } else {
        const schoolMorning=active('Morning') && active('Weekday') && phone>0
        const params=window.PluginManager?.parameters?.('NRGL_WorldMap')||{}
        const destinations=[]
        for (const [key,value] of Object.entries(params)) {
            if (!/^Location \d+$/.test(key) || !value) continue
            try {
                const row=JSON.parse(value), id=Number(row['Map Transfer ID'])
                if (Number.isInteger(id) && id>0 && infos[id] && !focus.optional.includes(id))
                    destinations.push({title:String(row.Title||''),id})
            } catch {}
        }
        const world=destinations.map(d=>d.id)
        const cacheKey=taskId(JSON.stringify([texts,people,clock]))
        if (agendaCache?.key!==cacheKey) {
            const quests=agenda(texts,new Map(),infos,destinations,clock)
            const phone=phoneAgenda(people,infos,destinations,clock)
            agendaCache={key:cacheKey,now:[...quests.now,...phone.now],later:[...quests.later,...phone.later]}
        }
        const {now,later}=agendaCache
        const available=now.filter(r=>!r.rest && r.goals.length)
        available.push(...dialogueTasks(ledger,clock,world))
        const unlocks=unlockTasks(raw,state,map,memory,indexData,focus.optional,pageRules,world)
        // Returning to a blocked door before meeting the person on this map
        // just repeats a failed excursion. Prefer the visible prerequisite.
        const local=unlocks.find(t=>t.goals.includes(map) && !exhaustedHere(t.event))
        function exhaustedHere(id) {
            return ledger.outcomes.slice(-10).some(o=>o.map===map && o.stage===focus.stage &&
                o.id===id && o.effect==='unchanged' && o.inventory===ledger.inventory &&
                raw.some(r=>r.event.id===id && r.index===o.page))
        }
        if (local) {
            available.unshift(local)
            focus.cues.add(local.event)
        }
        const school=schoolMorning && destinations.find(d=>/^school$/i.test(d.title) && !memory.maps[d.id])
        if (school) available.push({key:'school',goals:[school.id],world:[school.id],text:''})
        let selected=selectTask(ledger,available,map,focus.stage)
        if (!selected) {
            const exhausted=raw.filter(r=>exhaustedHere(r.event.id)).map(r=>r.event.id)
            const fallback=unlocks.filter(t=>!t.goals.includes(map) || !exhausted.includes(t.event))
            fallback.push(...continuations(indexData,state,focus.story,focus.optional,world,map,exhausted))
            selected=selectTask(ledger,fallback,map,focus.stage)
        }
        const rest=now.filter(r=>r.rest && r.goals.length)
        if (!selected && preferences.auto!==false && !preferences.avoid?.includes('@wait'))
            selected=selectTask(ledger,rest,map,focus.stage)
        focus.contact=selected?.contact
        if (selected?.contact) selected=meetingPlan(selected,map,clock,raw,flags,window.$dataCommonEvents)
        if (selected?.event && selected.goals.includes(map)) focus.cues.add(selected.event)
        focus.goals=selected?.goals||[]
        focus.worldGoals=(selected?.world||[]).filter(n=>n!==map)
        focus.mission=selected?.key||''
        if (selected) approachHints(raw,selected,focus.cues)
        for (const row of now) if (!row.rest && !row.goals.length) approachHints(raw,row,focus.cues)
        focus.waitFor=later.length && !selected && !focus.cues.size
        if (focus.waitFor && !preferences.avoid?.includes('@wait') && preferences.auto!==false) {
            for (const {event,pages,index} of raw) {
                const name=$gameMap.event(event.id)?.event()?.name||''
                if (pages[index]?.trigger===0 && /^(?:wait|rest|sleep|bed(?:select)?|pass time)$/i.test(name)
                    && pages[index].list.some(c=>c.code===102)) focus.cues.add(event.id)
            }
        }
    }
    focus.goals??=[]
    puzzlePlan(state,map,raw,focus)
    focus.blocked=excludedEvents(ledger,map,focus.stage,focus.mission)
    for (const e of raw) {
        if (!focus.blocked.has(e.event.id)) continue
        const previous=ledger.outcomes.findLast(x=>x.map===map && x.id===e.event.id)
        if (previous && previous.page!==undefined && previous.page!==e.index) focus.blocked.delete(e.event.id)
    }
    focus.worldGoals??=focus.goals.filter(n=>n!==$gameMap.mapId())
    return focus
}

let focusNow,worldHandled,detour,agendaCache
function handleWorld() {
    const scene=SceneManager._scene
    if (scene?.constructor?.name!=='Scene_Worldmap' || !Array.isArray(scene._locations)) {
        worldHandled=null
        return false
    }
    if (Date.now()-lastProgress>60000) {pause('מפת העולם לא הגיבה בזמן');return true}
    const started=SceneManager.isCurrentSceneStarted?.() ?? scene.isStarted?.()
    if (worldHandled===scene || !started || SceneManager.isSceneChanging() || scene.isBusy?.()) return true
    const goals=focusNow?.worldGoals||[]
    if (!focusNow) {pause('נדרשת בחירת יעד במפה');return true}
    const trips=memory.worldTrips ||= {}
    if (Object.keys(trips).length>20) memory.worldTrips={ [focusNow.stage]: trips[focusNow.stage]||{} }
    const seen=memory.worldTrips[focusNow.stage] ||= {}
    const origin=scene._locations.findIndex(x=>Number(x['Map Transfer ID'])===$gameMap.mapId())
    const i=worldIndex(scene._locations,scene._locSprites,origin,goals,seen)
    if (i<0 || !scene._locSprites[i].parent || typeof scene.mapTravel!=='function' ||
        typeof scene.updateMarker!=='function' || preferences.auto===false ||
        preferences.avoid?.includes('@travel')) {
        if (typeof scene.closeScene==='function' && preferences.auto!==false) {
            worldHandled=scene
            record('recover',{reason:'no_world_goal'})
            scene.closeScene()
        } else pause('מפת העולם · אין יעד זמין מאומת')
        return true
    }
    const entry=scene._locations[i]
    const to=Number(entry['Map Transfer ID'])
    if (missionLedger(memory).pending) memory.autopilot.pending.to=to
    if (preferences.avoid?.some(s=>normalized(s)===normalized(String(entry.Title)))) {
        pause('יעד שסומן להימנעות')
        return true
    }
    worldHandled=scene
    scene._playerLoc=i
    scene.updateMarker()
    if (scene._playerLoc!==i || SceneManager._scene!==scene) return true
    seen[to]=(seen[to]||0)+1
    record('world',{to})
    scene.mapTravel()
    return true
}

let indexData
async function tick() {
    if (!running || busy || saving || pipe?.readyState !== 1 || !pipe.onmessage) return
    const turn = epoch
    if (handleWorld()) return
    const s = observe()
    if (!s) {
        if (Date.now()-lastProgress>120000) pause('ממתין לסיום טעינת המשחק. לחצו המשך כשהמפה מוכנה.')
        return
    }
    busy = true
    try {
        if (s.scene !== lastScene || s.map?.id !== lastMap) {
            lastScene = s.scene
            lastMap = s.map?.id
            record('scene',{scene:s.scene,map:lastMap})
        }
        if (Date.now() - lastProgress > 90000) return pause('אין התקדמות. אפשר לשחק ידנית ולהמשיך.')
        let action, args = {}, target
        const choices = activeChoice(s)
        if (s.scene==='map' && !s.message && !choices?.length) {
            const win=mapCommand()
            if (win===ambiguousMenu) return pause('כמה תפריטים פתוחים. בחרו במשחק ולחצו המשך.')
            if (win) return offerMenu(win)
        }
        if (s.scene === 'title') {
            if (loaded) return
            const win = SceneManager._scene?._commandWindow
            if (!win?.active || !win.isOpen()) return
            const primary=localStorage.getItem(marker)
            const previous=localStorage.getItem(marker+'-previous')
            if (primary!==null || previous!==null) {
                status.textContent='משחזר שמירה'
                try {
                    await restore(JSON.parse(primary))
                } catch (error) {
                    if (turn!==epoch || !previous || previous===primary) throw error
                    const backup=JSON.parse(previous)
                    await restore(backup)
                    localStorage.setItem(marker,previous)
                    record('recover',{reason:'previous_save',slot:backup.slot})
                }
                loaded=true
                return
            }
            if (!win._list?.some(x => x.symbol === 'newGame' && x.enabled)) return pause('נדרשת פתיחה ידנית')
            action = 'title'
            args = {action:'new'}
        } else if (choices?.length) {
            if (!decisionWindow()) return
            if (!await readPrompt(s,choices,turn)) return
            const index = choiceIndex(choices)
            record('decision',{index,reason:singleChoice?'בחירה שלך':decision(choices).reason})
            if (index === null) return offer(choices)
            if (JSON.stringify(activeChoice(observe())) !== JSON.stringify(choices)) return
            action = 'select'
            args = {index}
        } else if (s.message) {
            if (s.message.waiting_for !== 'ok') return pause('נדרשת בחירה במשחק')
            await speakPage(s,turn)
            return
        } else if (s.scene === 'battle') {
            if (!s.battle?.inputting) return
            action = 'battle'
            args = {action:'auto',policy:'attack',timeout_ms:6000}
        } else if (stable(s)) {
            const id = s.map.id
            // Settled can be true before the followers finish gathering or
            // the airship reaches cruising altitude. Allow normal game frames.
            if (!$gamePlayer.canMove()) {
                await call('wait',{until:'ms',ms:240})
                return
            }
            const newMap = memory.map !== id
            const state=observeProgress(id)
            const ledger=missionLedger(memory)
            if (ledger.shot) {
                const shot=ledger.shot
                if (verifiedHit(shot,state)) {
                    ledger.hits=(ledger.hits||0)+1
                    delete ledger.puzzleAttempt
                    delete ledger.shot
                    record('outcome',{map:id,id:shot.id,effect:'puzzle_hit'})
                    memory.failed={}
                    lastProgress=Date.now()
                } else if ((shot.waits=(shot.waits||0)+1)<=10) {
                    await call('wait',{until:'ms',ms:300})
                    return
                } else {
                    delete ledger.shot
                    return pause('לא זוהתה פגיעה במטרה. הפעולה לא תישלח פעמיים.')
                }
            }
            const observation=observeTask(state,id)
            const verified=observeOutcome(ledger,observation)
            if (verified.effect==='passage') memory.failed={}
            if (verified.effect || verified.gains.length) record('outcome',verified)
            if (verified.gains.length) {
                for (const key of Object.keys(memory.visits)) if (key.endsWith('/door')) delete memory.visits[key]
                memory.edges={}
                memory.failed={}
            }
            if (newMap && memory.map) noteTravel(memory,memory.map,id,focusNow?.stage || memory.stage)
            if (pendingTarget && pendingTarget.map!==id) {
                const edge=pendingTarget.map+'/'+id
                const edges=memory.edges ||= {}
                edges[edge]=(edges[edge]||0)+1
                record('transfer',{from:pendingTarget.map,to:id})
            }
            pendingTarget=null
            if (newMap) {
                // Local path failures do not carry across rooms. Keep the
                // exhausted graph links and cross-map retry limits intact.
                memory.failed={}
                memory.transient=false
                memory.from = memory.map
                memory.map = id
                memory.maps[id] = (memory.maps[id] || 0) + 1
            }
            if (newMap || verified.gains.length || progressed(memory.facts,state,memory.tasks) || Date.now()-lastSave > 30*60*1000) await checkpoint(s)
            if (turn !== epoch || !stable(observe())) return
            const info = await call('list_events')
            if (turn !== epoch || !info?.ok) return
            const currentFacts=facts()
            if (!stable(observe()) || $gameMap.mapId()!==id || progressed(state,currentFacts,memory.tasks)) return
            if (!indexData) {
                indexData=atlas(catalog,window.$dataCommonEvents||[],pageRules)
                catalog=null
                record('atlas',{events:indexData.length,maps:new Set(indexData.map(e=>e.map)).size})
            }
            const raw=routeEvents(info.effect.events)
            focusNow=currentMission(currentFacts,raw)
            memory.stage=focusNow.stage
            const plan=analyze(id,raw,currentFacts,memory,indexData,window.$dataCommonEvents||[],focusNow)
            routeGoals=plan.goalMaps
            routeNeeds=plan.missing
            if (focusNow.puzzle) {
                const {target:event,tool}=focusNow.puzzle
                const point=aimPoint(event,tool)
                if (point) {
                    if (!stable(observe()) || id!==$gameMap.mapId() || turn!==epoch || !$gamePlayer.canMove()) return
                    return await puzzleInput(focusNow.puzzle,ledger,point,id)
                }
                const marked=plan.events.find(e=>e.id===event.id)
                if (marked) marked.aim={range:tool.range-1,
                    dx:Math.floor(Graphics.width/($gameMap.tileWidth()*2))-1,
                    dy:Math.floor(Graphics.height/($gameMap.tileHeight()*2))-1}
                if (tool.armed) return pause('המטרה לא נראית במצב כיוון')
            }
            target = targets(id,plan.events,memory,plan.goalMaps)[0]
            if (target || detour?.map!==id || detour.stage!==focusNow.stage ||
                !plan.events.some(e=>e.id===detour?.target.id && eventKey(id,e)===detour.target.key) ||
                (memory.failed?.[id+'/'+detour.target.id+'/'+detour.target.key]||0)>=2) detour=null
            if (!target) {
                target=detour?.target || recoverTarget(id,plan.events,memory,focusNow)
                if (target && !detour) {
                    detour={target,map:id,stage:focusNow.stage}
                    record('recover',{reason:'unexplored_route',map:id,to:target.to})
                }
            }
            if (target) record('plan',{map:id,id:target.id,to:target.to,reason:target.reason,goals:focusNow.goals.slice(0,6)})
            if (!target) {
                if (recoveries<1 && memory.transient) {
                    recoveries++
                    memory.failed={}
                    memory.transient=false
                    record('recover',{map:id})
                    await sleep(650)
                    return
                }
                if (deferTask(ledger,focusNow)) {
                    record('recover',{reason:'goal_exhausted',map:id})
                    return
                }
                await checkpoint(s)
                if (turn === epoch) pause('אין יעד חדש במפה. אפשר לעבור ידנית ולהמשיך.')
                return
            }
            const current = observe()
            if (!stable(current) || current.map.id !== id || current.player.x !== s.player.x || current.player.y !== s.player.y) return
            if (verifyLeg(ledger,{id:target.id,stage:focusNow.stage,mode:focusNow.puzzle?.target.id===target.id?'aim':null},observation)) {
                failed(id,target,'unreachable')
                markMiss(ledger,focusNow)
                record('recover',{reason:'oscillation',map:id,id:target.id})
                ledger.legs=[]
                return
            }
            const leg=await approach(target,plan.events,info.effect.events,turn,id)
            if (turn!==epoch || leg===undefined || !stable(observe()) || $gameMap.mapId()!==id ||
                $gamePlayer.x!==s.player.x || $gamePlayer.y!==s.player.y) return
            if (leg===false) {
                failed(id,target,'unreachable_with_avoidance')
                if (['route','objective'].includes(target.reason)) markMiss(ledger,focusNow)
                return
            }
            if (focusNow.puzzle?.target.id===target.id && !leg)
                return pause('אין נקודת לחיצה מאומתת בחידה')
            if (leg?.vehicle) {
                const {action:operation,vehicle}=leg
                status.textContent=operation==='board' ? 'עלייה לכלי תחבורה' : 'ירידה מכלי תחבורה'
                if (!useVehicle($gameMap,$gamePlayer,leg)) {
                    failed(id,target,'vehicle_unavailable')
                    return
                }
                memory.steps++
                record('vehicle',{operation,type:vehicle._type,map:id,id:target.id})
                await call('wait',{until:'ms',ms:480})
                return
            }
            action = leg ? 'walk' : target.action
            args = {...(leg || target.args), avoid_hazard:1}
        } else if (['shop','gameover','save','load','menu','name'].includes(s.scene)) {
            return pause('נדרשת פעולה ידנית במשחק')
        } else return
        const label = {walk:'ניווט',go_to:'ניווט',talk_to:'אינטראקציה',title:'משחק חדש',advance:'שיחה',battle:'קרב',select:'בחירה'}[action]
        const why={milestone:'שלב במשימה',detour:'מסלול חלופי',objective:'משימה',route:'בדרך ליעד',exit:'יציאה',supply:'דרישה למשימה',world:'מפת העולם',return:'חזרה ליעד'}
        status.textContent = (why[target?.reason] || label) + (s.map ? ' · מפה '+s.map.id : '')
        const signature = JSON.stringify([action,args?.index,s.message?.context, s.map?.id, s.player?.x, s.player?.y, target?.key, s.message?.text, choices])
        stuck = signature === previousCommand ? stuck+1 : 0
        previousCommand = signature
        if (stuck>2 && target) {
            failed(s.map.id,target,'unreachable')
            stuck=0
            record('recover',{reason:'repeated_leg',id:target.id})
            return
        }
        if (stuck > 3) return pause('זוהתה חזרה על אותה פעולה')
        const win = action==='select' && decisionWindow()
        const callback = win && $gameMessage._choiceCallback
        let result
        if (action==='select') {
            if (!confirmChoice(win,callback,choices,args.index))
                return pause('הבחירה השתנתה. נדרשת בדיקה.')
            singleChoice=null
            if (callback===$gameMessage._choiceCallback && win===decisionWindow())
                return pause('המשחק לא אישר את הבחירה.')
            const attempts=choiceContexts.get(callback)?.attempts
            if (attempts && !attempts.includes(args.index)) attempts.push(args.index)
            result={ok:true,status:'done',state:observe()}
        } else {
            result=await call(action,args)
        }
        if (turn !== epoch || !result) return
        if (target) {
            const after=observe()
            const changed=after?.map?.id && after.map.id!==s.map.id
            const activated=after?.message || after?.choices || changed ||
                ((args.bump || args.arrives) && result.status==='interrupted' && ($gameMap.isEventRunning() || $gamePlayer.isTransferring()))
            if (action==='walk' && !changed && !args.bump && !args.arrives) {
                if (!result.ok && !activated) failed(s.map.id,target,result.reason||result.status)
            } else if (result.status==='done' || activated) {
                memory.visits[target.key]=(memory.visits[target.key]||0)+1
                detour=null
                pendingTarget={map:s.map.id,id:target.id}
                const before=observeTask(lastFacts,s.map.id)
                missionLedger(memory).pending={...pendingTarget,to:target.to,page:target.page,mission:focusNow.mission,stage:focusNow.stage,
                    contact:focusNow.contact,passage:target.passage,x:s.player.x,y:s.player.y,items:JSON.stringify(before.items),clock:before.clock,gates:before.gates}
            } else failed(s.map.id,target,result.reason||result.status)
        }
        memory.steps++
        record('action',{action,id:target?.id,status:result.status,reason:result.reason,
            map:result.state?.map?.id,x:result.state?.player?.x,y:result.state?.player?.y})
        if (result.ok && !stuck) lastProgress = Date.now()
        if (!result.ok && !target && !win && !(action==='advance' && result.status==='partial')) return pause('פעולה לא הושלמה. נדרשת בדיקה במשחק.')
        await sleep(170)
    } catch (error) {
        record('error',{kind:error.name,line:error.stack?.match(/<anonymous>:(\d+)/)?.[1]})
        if (turn === epoch) pause('הפעולה נכשלה. השמירה הקודמת נשמרה.')
    } finally {
        busy = false
    }
}

window.hermesRPG = {report:() => ({running,busy:busy||saving||!!settling,log:log.slice(),steps:memory.steps,
    metrics:memory.autopilot && {milestones:memory.autopilot.milestones,objectives:memory.autopilot.objectives,
        puzzleHits:memory.autopilot.hits||0,rotations:memory.autopilot.rotations,transfers:memory.autopilot.transfers,noEffect:memory.autopilot.noEffect},
    maps:{...memory.maps},pending:Object.values(memory.tasks||{}),slot:memory.slot, facts:lastFacts})}
button.click()
async function schedule() {
    try { await tick() }
    catch { pause('שגיאה בקריאת מצב המשחק') }
    setTimeout(schedule,running?250:750)
}
schedule()
