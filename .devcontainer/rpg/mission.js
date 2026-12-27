'use strict'
// Keep numerical evidence and opaque identifiers in the same atomic record as
// the native save. Never persist journal text, speech, or a pending UI action.
function missionLedger(memory) {
    return memory.autopilot ||= {turn:0, tick:0, high:{}, milestones:0, objectives:0,
        misses:{}, outcomes:[], legs:[], rotations:0, noEffect:0, transfers:0}
}
function taskId(text) {
    let n=0
    for (const c of text) n=(Math.imul(n,31)+c.codePointAt(0))|0
    return String(n)
}
function taskClock(text,hour) {
    const when=text.toLowerCase().match(/\b(morning|noon|afternoon|evening|night)\b/g)
    if (!hour || !when || when.includes(hour.toLowerCase())) return 'now'
    return 'later'
}
function objectiveEvidence(state,data,system) {
    const out={}
    for (const [i,name] of (data.variables||[]).entries())
        if (/\b(prog|story|quest|mission|progress)\b/i.test(name) && Number.isFinite(state.vars[i]))
            out['v'+i]=state.vars[i]
    for (const [i,name] of (data.switches||[]).entries())
        if (state.flags[i] && /^(?:phone collected|.+ phone number|day\s*\d+\s*complete)$|\b(?:quest|mission)\b.*\bcomplete(?:d)?$/i.test(name))
            out['s'+i]=1
    for (const [id,indices] of Object.entries(system?._questsObjectivesCompleted||{}))
        if (/^\d+$/.test(id) && Array.isArray(indices))
            for (const i of indices) if (/^\d+$/.test(i)) out['q'+id+'.'+i]=1
    return out
}
function evidenceKey(proof) {
    return taskId(JSON.stringify(proof))
}
function verifyLeg(l,target,now) {
    const signature=[now.map,now.x,now.y,target.id,target.stage].join('/')
    const a=l.legs
    a.push(signature)
    if (a.length>12) a.shift()
    return a.filter(x=>x===signature).length>=3
}
function failureKey(stage,mission) { return stage+':'+mission }
function markMiss(l,target) {
    if (!target?.mission) return
    const k=failureKey(target.stage,target.mission)
    const row=l.misses[k] ||= {count:0,until:0}
    if (++row.count>=2) {
        row.until=l.turn+8
        l.rotations++
        row.count=0
        if (l.active===target.mission) l.active=null
    }
    if (Object.keys(l.misses).length>48) delete l.misses[Object.keys(l.misses)[0]]
}
function deferTask(l,focus) {
    if (!focus.mission || l.active!==focus.mission || l.stage!==focus.stage) return false
    // With no legal action the turn counter cannot advance. Rotate immediately
    // instead of waiting for a second action result that will never arrive.
    l.misses[failureKey(focus.stage,focus.mission)]={count:0,until:l.turn+8}
    if (Object.keys(l.misses).length>48) delete l.misses[Object.keys(l.misses)[0]]
    l.rotations++
    l.active=null
    return true
}
function selectTask(l,rows,map,stage) {
    if (l.stage!==stage) {l.active=null;l.stage=stage}
    const available=rows.filter(t=>!(l.misses[failureKey(stage,t.key)]?.until>l.turn))
    const selected=available.find(t=>t.key===l.active) || available.find(t=>t.goals.includes(map)) || available[0]
    l.active=selected?.key||null
    return selected
}
function observeOutcome(l,now) {
    const inventory=taskId(JSON.stringify(now.items))
    if (l.inventory!==undefined && l.inventory!==inventory) {
        l.misses={}
        l.legs=[]
    }
    l.inventory=inventory
    const gains=[]
    for (const [k,v] of Object.entries(now.proof)) {
        if (l.initialized && v>(l.high[k]??0)) gains.push(k)
        l.high[k]=Math.max(l.high[k]||0,v)
    }
    l.initialized=true
    l.milestones+=gains.length
    l.objectives+=gains.filter(k=>k.startsWith('q')).length
    if (gains.length) {
        l.misses={}
        l.active=null
        l.legs=[]
    }
    const p=l.pending
    delete l.pending
    if (!p) return {gains}
    l.turn++
    const moved=now.map!==p.map
    if (moved) l.transfers++
    const effect=gains.length?'milestone':moved?(p.to && p.to!==now.map?'redirect':'transfer'):
        p.passage && Math.abs(p.x-now.x)+Math.abs(p.y-now.y)>1?'passage':
        p.items && p.items!==JSON.stringify(now.items)?'inventory':
        p.clock && p.clock!==now.clock?'clock':p.gates && p.gates!==now.gates?'condition':'unchanged'
    if (effect==='unchanged') {
        l.noEffect++
        markMiss(l,p)
    }
    if (!moved && p.to && effect!=='milestone' && effect!=='unchanged') markMiss(l,p)
    const result={map:p.map,id:p.id,to:now.map,stage:p.stage,mission:p.mission,effect,turn:l.turn,inventory,page:p.page}
    l.outcomes.push(result)
    if (l.outcomes.length>64) l.outcomes.shift()
    return {...result,gains}
}
function excludedEvents(l,map,stage,mission) {
    const blocked=new Set()
    for (const e of l.outcomes.slice(-10)) {
        if (e.map!==map || e.stage!==stage || e.mission!==mission) continue
        if (e.effect==='unchanged' && e.inventory===l.inventory) blocked.add(e.id)
        if (e.to!==map && l.outcomes.slice(-10).filter(x=>x.stage===stage && x.map===map && x.to===e.to && x.id===e.id).length>=2)
            blocked.add(e.id)
    }
    return blocked
}
if (typeof module!=='undefined' && typeof window==='undefined')
    module.exports={missionLedger,observeOutcome,deferTask,selectTask,verifyLeg,objectiveEvidence,taskClock,excludedEvents}

function agenda(texts,locations,infos,destinations,hour) {
    const match=typeof missionRoute==='function'?missionRoute:require('./planner.js').missionRoute
    const now=[], later=[]
    for (const text of texts) {
        const loc=locations.get(text)
        const hint=(loc||text).toLowerCase()
        const world=destinations.filter(d=>d.title && (loc ? hint===d.title.toLowerCase() :
            d.title.length>=4 && hint.includes(d.title.toLowerCase()))).map(d=>d.id)
        const goals=[...new Set([...world,...match([text],infos,locations).goals])]
        const row={key:taskId(text+'|'+(loc||'')),goals,world,text}
        if (taskClock(text,hour)==='later') later.push(row)
        else now.push(row)
    }
    return {now,later}
}

function currentHour(state) {
    const names=window.$dataSystem.switches
    return ['Morning','Noon','Afternoon','Evening','Night'].find(s=>state.flags[names.indexOf(s)])||''
}
function observeTask(state,map) {
    return {map,x:$gamePlayer.x,y:$gamePlayer.y,proof:objectiveEvidence(state,$dataSystem,$gameSystem),
        items:state.items,clock:currentHour(state),gates:taskId(JSON.stringify([state.flags,state.self,state.actors]))}
}
function approachHints(raw,selected,cues) {
    const words=text=>text.replace(/([a-z])([A-Z])/g,'$1 $2').toLowerCase().match(/[\p{L}]{3,}/gu)||[]
    const tokens=new Set(words(selected.text))
    const ignore=new Set('the and door room event exit cutscene home outside inside school with day morning night her him girl teacher talk speak'.split(' '))
    for (const {event,pages,index} of raw) {
        const page=pages[index]
        if (!page || page.trigger!==0 || event.destination || event.hazard) continue
        const title=$gameMap.event(event.id)?.event()?.name||''
        const aliases=words(title)
        if (aliases.some(a=>!ignore.has(a) && tokens.has(a))) cues.add(event.id)
    }
}
if (typeof module!=='undefined' && typeof window==='undefined') module.exports.agenda=agenda

// Follow only deterministic numeric IF arms in the live page. A common
// event, script or earlier write can invalidate the observation. Never
// interpret such code, or infer the effects of a branch after a jump.
function storyPath(list,state,story) {
    const commands=[], frames=[]
    let match=false, uncertain=false, transfer=null, opaque=false
    if (list.length>8192) return {commands:[],match}
    for (const c of list) {
        const level=c.indent||0
        if (c.code===411 && frames.at(-1)?.level===level) {
            const top=frames.at(-1)
            top.active=top.parent && top.test===false
            top.stage=false
            continue
        }
        if (c.code===412 && frames.at(-1)?.level===level) {
            frames.pop()
            continue
        }
        const parent=!frames.length || frames.at(-1).active
        if (c.code===111) {
            const [kind,key,type,value,op]=c.parameters
            let test=null
            if (parent && !uncertain) {
                if (kind===0) test=!!state.flags[key]===(type===0)
                if (kind===1 && type===0 && Number.isFinite(value)) {
                    const v=state.vars[key]??0
                    test=[v===value,v>=value,v<=value,v>value,v<value,v!==value][op]??null
                }
            }
            if (parent && test===null) opaque=true
            frames.push({level,parent,test,active:parent && test===true,
                stage:kind===1 && test===true && op===0 && story.has(key)})
            continue
        }
        if (!parent) continue
        if (!uncertain && frames.some(f=>f.stage) && [101,102,117,121,122,126,201].includes(c.code)) match=true
        if (c.code===201 && !uncertain && !opaque) transfer={...c,indent:0}
        commands.push(c)
        if ([115,119,113,201].includes(c.code)) break
        // Recognize only literal graphics preloads. Check every continuation
        // line, including after a recognized call, without evaluating scripts.
        if (c.code===355 || c.code===655) {
            if (!/^\s*Galv\.CACHE\.load\('pictures',\s*'[\w .-]+'\);?\s*$/.test(c.parameters[0])) uncertain=true
        } else if (c.code===356) {
            if (!/^LAYER (?:REFRESH|\d+ \d+ [\w.-]+(?: -?\d+){7})$/i.test(c.parameters[0])) uncertain=true
        } else if ([102,112,117,121,122,123,357].includes(c.code)) uncertain=true
    }
    return {commands,match,transfer,resolved:!uncertain && !opaque}
}
if (typeof module!=='undefined' && typeof window==='undefined') module.exports.storyPath=storyPath
