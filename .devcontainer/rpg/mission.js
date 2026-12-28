'use strict'
// Keep numerical evidence and opaque identifiers in the same atomic record as
// the native save. Never persist journal text, speech, or a pending UI action.
function missionLedger(memory) {
    return memory.autopilot ||= {turn:0, tick:0, high:{}, milestones:0, objectives:0,
        misses:{}, outcomes:[], legs:[], rotations:0, noEffect:0, transfers:0, hints:0}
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
    const signature=[now.map,now.x,now.y,target.id,target.stage,target.mission||'',...(target.mode?[target.mode]:[])].join('/')
    const a=l.legs
    a.push(signature)
    if (a.length>12) a.shift()
    return a.filter(x=>x===signature).length>=3
}
function failureKey(stage,mission) { return stage+':'+mission }
function recoveryTick(l) {
    l.recovery=(l.recovery||0)+1
    l.backoff=Math.min(6,(l.backoff||0)+1)
    return Math.min(30000,750*2**(l.backoff-1))
}
function opportunity(l) {return l.turn+(l.recovery||0)}
function markMiss(l,target) {
    if (!target?.mission) return
    const k=failureKey(target.stage,target.mission)
    const row=l.misses[k] ||= {count:0,until:0}
    if (++row.count>=2) {
        row.until=opportunity(l)+8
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
    l.misses[failureKey(focus.stage,focus.mission)]={count:0,until:opportunity(l)+8}
    if (Object.keys(l.misses).length>48) delete l.misses[Object.keys(l.misses)[0]]
    l.rotations++
    l.active=null
    return true
}
function selectTask(l,rows,map,stage) {
    if (l.stage!==stage) {l.active=null;l.stage=stage}
    const available=rows.filter(t=>!(l.misses[failureKey(stage,t.key)]?.until>opportunity(l)))
    const selected=available.find(t=>t.key===l.active) || socialOrder(l,available,map)[0]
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
    const gains=[],changes=[]
    for (const [k,v] of Object.entries(now.proof)) {
        if (l.initialized && v>(l.high[k]??0)) {
            gains.push(k)
            changes.push([k,l.previous ? (l.previous[k]??0) : (l.high[k]??0),v])
        }
        l.high[k]=Math.max(l.high[k]||0,v)
    }
    l.previous={...now.proof}
    l.initialized=true
    l.milestones+=gains.length
    l.objectives+=gains.filter(k=>k.startsWith('q')).length
    if (gains.length) {
        l.backoff=0
        l.misses={}
        l.active=null
        l.legs=[]
    }
    const p=l.pending
    delete l.pending
    if (!p) return {gains,changes}
    l.turn++
    const moved=now.map!==p.map
    if (moved) l.transfers++
    if (gains.length && !moved) {
        const recent=l.contacts ||= {}
        for (const k of gains) if (k.startsWith('v')) recent[k.slice(1)]=l.turn
        if (p.contact && gains.includes('v'+p.contact)) recent[p.contact]=l.turn
    }
    if (l.clues && !moved)
        l.clues=l.clues.filter(c=>!(c.map===now.map && c.turn<l.turn-1 &&
            (c.key===p.mission || gains.includes('v'+c.contact))))
    const effect=gains.length?'milestone':moved?(p.to && p.to!==now.map?'redirect':'transfer'):
        p.passage && Math.abs(p.x-now.x)+Math.abs(p.y-now.y)>1?'passage':
        p.items && p.items!==JSON.stringify(now.items)?'inventory':
        p.clock && p.clock!==now.clock?'clock':p.gates && p.gates!==now.gates?'condition':'unchanged'
    if (l.followUp?.map===p.map && (p.id===l.followUp.id || moved)) delete l.followUp
    if (!moved && p.dialogue && !p.to && (effect==='inventory' || effect==='condition')) {
        const who=l.lastExchange
        if (who && who.map!==now.map && l.turn-who.turn<=10 && (effect==='inventory' || who.item))
            l.followUp={map:who.map,id:who.id,turn:l.turn}
        l.lastExchange={map:now.map,id:p.id,turn:l.turn,item:effect==='inventory'}
    }
    if (effect==='unchanged') {
        l.noEffect++
        l.hints=(l.hints||0)+1
        markMiss(l,p)
    }
    if (!moved && p.to && effect!=='milestone' && effect!=='unchanged') markMiss(l,p)
    const skills=l.skills ||= {}
    const signature=[p.map,p.id,p.to||0,...(p.mission?[p.mission]:[])].join('/')
    const skill=skills[signature] ||= {success:0,failure:0}
    const ok=p.to ? p.to===now.map : gains.length || ['inventory','passage','clock'].includes(effect)
    if(ok) skill.success++
    else if(effect==='unchanged' || p.to) skill.failure++
    Object.assign(skill,{stage:p.stage,page:p.page,action:p.action,effect,observed:now.map,changes,turn:l.turn})
    if(Object.keys(skills).length>96) delete skills[Object.keys(skills)[0]]
    const result={map:p.map,id:p.id,to:now.map,stage:p.stage,mission:p.mission,effect,turn:l.turn,inventory,page:p.page}
    l.outcomes.push(result)
    if (l.outcomes.length>64) l.outcomes.shift()
    return {...result,gains,changes}
}
function excludedEvents(l,map,stage,mission) {
    const blocked=new Set()
    for (const e of l.outcomes.slice(-10)) {
        if (e.map!==map || e.stage!==stage || e.mission!==mission) continue
        if (e.effect==='unchanged' && e.inventory===l.inventory) blocked.add(e.id)
        if (e.to!==map && l.outcomes.slice(-10).filter(x=>x.stage===stage && x.mission===mission &&
            x.map===map && x.to===e.to && x.id===e.id).length>=2)
            blocked.add(e.id)
    }
    return blocked
}
if (typeof module!=='undefined' && typeof window==='undefined')
    module.exports={recoveryTick,missionLedger,observeOutcome,deferTask,selectTask,verifyLeg,objectiveEvidence,taskClock,excludedEvents}

function memoryPressure(heap,ratio=0.9) {
    const used=Number(heap?.usedJSHeapSize),limit=Number(heap?.jsHeapSizeLimit)
    return used>0 && limit>0 && used/limit>=ratio
}
if (typeof module!=='undefined' && typeof window==='undefined') module.exports.memoryPressure=memoryPressure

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
        if (!page || page.trigger!==0 || (event.destination && event.destination.active!==false) || event.hazard) continue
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

// The phone plugin indexes its icon by whole hundreds. A missing note
// does not mean the contact vanished. Never infer hidden relationships.
function contacts(relations,state) {
    const rows=[]
    for (const r of Array.isArray(relations)?relations:[]) {
        const id=Number(r?.variableId)
        if (!Number.isSafeInteger(id) || id<1 || !Array.isArray(r.chadNotes) ||
            r.phoneDisplaySwitchId>0 && !state.flags[r.phoneDisplaySwitchId]) continue
        const level=state.vars[id]??0
        const cur=r.chadNotes.find(x=>String(x?.relLevel)===String(level))
        const loc=r.mapDisplaySwitchId>0 && !state.flags[r.mapDisplaySwitchId]?'':cur?.loc
        rows.push({id,level,hearts:Math.max(0,Math.trunc(level/100)),name:String(r.name||'').slice(0,48),
            note:typeof cur?.note==='string'?cur.note.trim().slice(0,500):'',loc:typeof loc==='string'?loc.slice(0,90):''})
        if (rows.length===48) break
    }
    return rows
}

function socialOrder(l,rows,map) {
    const score=t=>{
        const age=l.turn-(l.contacts?.[t.contact]??-100)
        return (t.journal?45:0)+(t.marker?32:0)+(t.rest?-1000:0)+(t.goals.includes(map)?10:0)+(t.clue?5:0)
            -(t.contact && age<6?(6-age)*12:0)
    }
    return [...rows].sort((a,b)=>score(b)-score(a))
}

function learnClue(l,text,infos,contact,hour) {
    if (!text || !Array.isArray(infos)) return
    const route=typeof missionRoute==='function'?missionRoute:require('./planner.js').missionRoute
    for (const line of text.slice(0,1200).split(/[.!。;\n]/)) {
        if (/[?]|\b(?:not|never|avoid|don't|don’t|can't|if|maybe|instead|or|yesterday|tomorrow)\b|אל ת|אולי|מחר/iu.test(line) ||
            !/\b(?:meet me|meet us|come (?:to|by)|go to|head to|find me|wait for me|visit me|talk to|speak to|look for|return to)\b|ניפגש|בואו? ל|חכה לי|דבר עם|חפש את/iu.test(line)) continue
        const goals=route([line],infos).goals
        if (goals.length!==1) continue
        const when=line.match(/\b(morning|noon|afternoon|evening|night)\b/ig)
        if (when?.length>1) continue
        const time=when?.[0]?.toLowerCase()||''
        const map=goals[0], key=['hint',contact||0,map,time].join('/')
        const clues=l.clues ||= []
        if (!clues.some(c=>c.key===key)) clues.push({key,map,time,contact,turn:l.turn,at:hour})
        if (clues.length>10) clues.shift()
    }
}

function dialogueTasks(l,hour,world) {
    l.clues=(l.clues||[]).filter(c=>l.turn-c.turn<=20)
    return l.clues.filter(c=>!c.time || c.time===hour.toLowerCase()).map(c=>({
        key:c.key,goals:[c.map],world:world.includes(c.map)?[c.map]:[],text:'',clue:true,contact:c.contact
    }))
}
if (typeof module!=='undefined' && typeof window==='undefined')
    Object.assign(module.exports,{contacts,socialOrder,learnClue,dialogueTasks})

function phoneAgenda(rows,infos,destinations,hour) {
    const result={now:[],later:[]}
    for (const c of rows) {
        if (!c.note && !c.loc) continue
        const locations=new Map()
        if (c.loc) locations.set(c.note,c.loc)
        const plan=agenda([c.note],locations,infos,destinations,hour)
        const timing=plan.now.length?'now':'later'
        const task=plan[timing][0]
        const rest=/\b(?:sleep|wait until|pass (?:the )?time|rest until|go to bed)\b|לישון|להעביר זמן/iu.test(c.note)
        result[timing].push({...task,contact:c.id,hearts:c.hearts,rest,
            key:['contact',c.id,c.level,task.key].join('/'),text:c.name+' '+c.note})
    }
    return result
}
if (typeof module!=='undefined' && typeof window==='undefined') module.exports.phoneAgenda=phoneAgenda

function meetingPlan(task,map,clock,raw,flags,common) {
    const inside=task.goals.filter(id=>!task.world.includes(id))
    const entrance=inside.length && task.world.includes(map)
    const goals=entrance ? inside : task.goals
    const world=task.goals.includes(map) ? [] : task.world
    let event
    if (goals.includes(map) && clock && /\bafter\b.{0,35}\b(?:lesson|class)\b/i.test(task.text)) {
        const lessons=raw.filter(({event:e,pages,index})=>{
            const p=pages[index]
            if (!p || !e.commands || e.hazard || ![0,1].includes(e.trigger)) return false
            const c=p.conditions
            return ['switch1','switch2'].some(k=>c[k+'Valid'] && flags[c[k+'Id']]===clock) &&
                p.list.some(a=>a.code===102 && a.parameters[0]?.some?.(v=>/^pay attention$/i.test(v))) &&
                p.list.some(a=>a.code===117 && !a.indent && /^advance time period$/i.test(common?.[a.parameters[0]]?.name))
        })
        if (lessons.length===1) event=lessons[0].event.id
    }
    return {...task,goals,world,event:event??task.event}
}
if (typeof module!=='undefined' && typeof window==='undefined') module.exports.meetingPlan=meetingPlan

// A handoff is a navigation hypothesis, never proof of completing a task.
// A changed conversation followed by a changed exchange elsewhere can
// justify retracing a known route once. Expire it at arrival or timeout.
function followUp(l,map,raw=[]) {
    const goal=l.followUp
    if (!goal) return
    const here=goal.map===map
    const speaker=here && raw.some(({event,pages,index})=>event.id===goal.id && !event.hazard &&
        event.trigger===0 && !event.destination && pages[index]?.list.some(c=>[101,102].includes(c.code)))
    if ((here && !speaker) || l.turn-goal.turn>8) {
        delete l.followUp
        return
    }
    return {key:['return',goal.map,goal.id,goal.turn].join('/'),goals:[goal.map],world:[],text:'',event:here?goal.id:undefined}
}
if(typeof module!=='undefined' && typeof window==='undefined') module.exports.followUp=followUp
