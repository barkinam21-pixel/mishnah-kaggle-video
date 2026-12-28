// Pure policy shared by both engines. No dialogue or save ever leaves this browser.
'use strict'

function choose(labels, preferences) {
    const normalize = s => s.normalize('NFC').trim().replace(/\s+/gu,' ').toLowerCase()
    const blocked = /\b(?:buy|sell|pay|erase|quit|overwrite|delete|discard|purchase|comprar|vender|pagar|apagar|excluir)\b|מחוק|מחיקה|קני[יה]|לקנות|מכור|תשלום|לשלם|צא מהמשחק/iu
    const avoid = (preferences.avoid || []).map(normalize)
    const names = labels.map(normalize)
    for (const name of (preferences.prefer || []).map(normalize)) {
        if (!name || avoid.includes(name) || blocked.test(name)) continue
        // Some games render a changing numerical value after the option name.
        const base = n => n.replace(/\s*->\s*\d+$/, '')
        const hits = names.flatMap((n,i) => name === n || name === base(n) ? [i] : [])
        if (hits.length === 1) {
            const n = names[hits[0]]
            if (!blocked.test(n) && !avoid.includes(n) && !avoid.includes(base(n))) return hits[0]
        }
    }
    return null
}

// Inspect only live engine data. Never evaluate game scripts or change event flags.
function passed(condition, state) {
    const [kind,id,op,value] = condition
    if (kind === 'actor') return !!state.actors?.includes(id)
    if (kind === 'item') return (state.items[id] || 0) >= (op || 1)
    if (kind === 'flag') return !!state.flags[id] === op
    if (kind === 'self') return !!state.self[id] === op
    if (kind === 'var') {
        const x = state.vars[id] ?? 0
        const threshold=condition[4] ? state.vars[value] ?? 0 : value
        return [x===threshold,x>=threshold,x<=threshold,x>threshold,x<threshold,x!==threshold][op] === true
    }
    return false
}

// Clocks and step counters can change on every frame. Reopen previously
// exhausted routes only when a variable crosses an observed quest threshold.
function progressed(before, after, tasks = {}) {
    if (!before) return true
    if (['items','flags','self','actors'].some(key=>JSON.stringify(before[key])!==JSON.stringify(after[key]))) return true
    return Object.values(tasks).some(task=>task.pending.some(gates=>gates.some(g=>
        g[0]==='var' && passed(g,before)!==passed(g,after))))
}

function conditions(page, map, id, rules={}) {
    const p = page.conditions, out = []
    for (const k of ['switch1','switch2'])
        if (p[k+'Valid']) out.push(['flag',p[k+'Id'],true])
    if (p.itemValid) out.push(['item',p.itemId])
    if (p.variableValid) {
        const exact=rules.negativeExact && p.variableValue<0 ||
            p.variableValue===0 && rules.zeroSwitch!=null && p.switch1Id===rules.zeroSwitch
        out.push(['var',p.variableId,exact?0:1,exact?Math.abs(p.variableValue):p.variableValue])
    }
    if (p.selfSwitchValid) out.push(['self',[map,id,p.selfSwitchCh].join(','),true])
    if (p.actorValid) out.push(['actor',p.actorId])
    return out
}

function branches(commands,map,id) {
    const result = []
    for (const command of commands) {
        if (command.code !== 111) continue
        const [kind,key,a,b,op] = command.parameters
        if (kind === 4 && a===0) result.push(['actor',key])
        if (kind === 1 && a===1) result.push(['var',key,op,b,true])
        if (kind === 8) result.push(['item',key])
        if (kind === 0) result.push(['flag',key,a===0])
        if (kind === 1 && a === 0) result.push(['var',key,op,b])
        if (kind === 2) result.push(['self',[map,id,key].join(','),a===0])
    }
    return result
}

// Inline only declarative common-event calls. Never run a script to predict a
// route. A recursive, missing or excessively large call chain is not a target.
function expand(list, common) {
    if (!list.some(c=>c.code===117)) return list
    const path=new Set(), result=[]
    let budget=4096
    function walk(commands,depth,offset) {
        if (!Array.isArray(commands) || depth>12) return false
        for (const c of commands) {
            if (--budget<0) return false
            const indent=(c.indent||0)+offset
            if (c.code!==117) {
                result.push(offset ? {...c,indent} : c)
                continue
            }
            const id=c.parameters[0]
            if (!Number.isInteger(id) || path.has(id)) return false
            path.add(id)
            if (!walk(common[id]?.list,depth+1,indent)) return false
            path.delete(id)
        }
        return true
    }
    return walk(list,0,0) ? result : []
}

function directDoor(list,state) {
    const doors=list.filter(c=>c.code===201)
    if (doors.length!==1 || doors[0].indent) return null
    const [kind,key]=doors[0].parameters
    if (kind===1 && !state) return {variable:key}
    const id=kind===1 ? state.vars[key] : kind===0 ? key : null
    return Number.isInteger(id) && id>0 ? {map_id:id} : null
}

function effects(list) {
    const gives=[]
    for (const c of list) {
        if (c.indent) continue
        const [id,a,b,d]=c.parameters||[]
        if (c.code===129 && a===0) gives.push('actor/'+id)
        if (c.code===122 && d===0 && [0,1,2].includes(b) && Number.isSafeInteger(id) && Number.isSafeInteger(a) && a-id<32)
            for (let i=id;i<=a;i++) gives.push('var/'+i)
        if (c.code===126 && a===0 && b===0 && d>0) gives.push('item/'+id)
        if (c.code===121 && b===0 && Number.isSafeInteger(id) && Number.isSafeInteger(a) && a-id<32)
            for (let i=id;i<=a;i++) gives.push('flag/'+i)
    }
    return gives
}

function atlas(catalog,common,rules) {
    const result=[]
    for (const [key,events] of Object.entries(catalog)) {
        const map=Number(key)
        for (const event of events) {
            const pages=event.pages.map(page=>{
                const gates=conditions(page,map,event.id,rules)
                if (page.trigger===0 && page.list.some(c=>c.code===108 && c.parameters[0]===1))
                    return {gates,marker:true}
                const unlocks=page.trigger===0 && !page.list.some(c=>[301,302].includes(c.code)) ?
                    page.list.filter(c=>!c.indent && c.code===121 && c.parameters[0]===c.parameters[1] &&
                        c.parameters[2]===0 && Number.isInteger(c.parameters[0])).map(c=>c.parameters[0]) : []
                const list=expand(page.list,common)
                if ([0,1,2].includes(page.trigger) && list.length===1 && list[0].code===356 &&
                    list[0].parameters[0]===1 && !list[0].indent) return {gates,world:true}
                if (![0,1,2].includes(page.trigger) ||
                    list.some(c=>[301,302,355,356,357].includes(c.code))) return {gates,unlocks}
                const door=directDoor(list)
                const gate=gates.find(([kind])=>kind==='var')
                const advances=gate && list.some(c=>{
                    if (c.indent || c.code!==122) return false
                    const [lo,hi,op,mode,n]=c.parameters
                    return lo===gate[1] && hi===lo && mode===0 &&
                        ((op===0 && n===gate[3]+1) || (op===1 && n===1))
                })
                return {gates,unlocks,to:door?.map_id,variable:door?.variable,gives:effects(list),
                    next:advances ? [gate[1],gate[3]] : null}
            })
            if (pages.some(p=>p.marker || p.world || p.to || p.variable || p.gives?.length || p.unlocks?.length)) result.push({map,id:event.id,pages})
        }
    }
    return result
}

// Work backwards from requirements observed in play. Only predict doors on
// distant maps. Bridge observations always replace the local predictions.
function supplies(index,map,state,memory,wanted,events) {
    const sources=new Map(), predicted={}
    for (const entry of index) {
        const active=entry.pages.findLast(p=>p.gates.every(g=>passed(g,state)))
        const to=active?.variable ? state.vars[active.variable] : active?.to
        if (entry.map!==map && Number.isInteger(to) && to>0 && !memory.maps?.[entry.map]) {
            const edges=predicted[entry.map] ||= []
            if (!edges.includes(to)) edges.push(to)
        }
        for (const page of entry.pages) {
            if (page!==active && page.gates.every(g=>passed(g,state))) continue
            for (const gift of page.gives||[]) {
                if (!sources.has(gift)) sources.set(gift,[])
                sources.get(gift).push({entry,page})
            }
        }
    }
    const queue=[...wanted], seen=new Set(), goals=new Set()
    for (const key of queue) {
        if (seen.has(key)) continue
        if (seen.size>=128) break
        seen.add(key)
        for (const {entry,page} of sources.get(key)||[]) {
            const unmet=page.gates.filter(g=>!passed(g,state))
            if (!unmet.length) {
                if (entry.map!==map) goals.add(entry.map)
            } else for (const [kind,id] of unmet) {
                if (['flag','item','actor','var'].includes(kind)) queue.push(kind+'/'+id)
            }
        }
    }
    for (const e of events) e.needed=e.gives.some(k=>seen.has(k))
    return {goals,predicted}
}

function eventKey(map,e) {
    const phase=(e.milestone || e.cue || e.world || e.passage) && e.focus?.stage
    const intent=e.focus?.mission || ''
    return [map,e.cluster || e.id,e.pageIndex,...(e.held || [])].join('/')+
        (phase ? '/stage/'+phase : '')+
        (intent ? '/intent/'+intent : '')+
        (e.destination?.map_id ? '/door' : '')
}

function analyze(map, data, state, memory, indexData=[], common=[], focus={}) {
    const optional=new Set(focus.optional||[])
    const tasks = memory.tasks ||= {}
    for (const [key,task] of Object.entries(tasks))
        if (optional.has(task.map) || task.map===map) delete tasks[key]
    const graph = memory.graph ||= {}
    graph[map] = []
    const groups = new Map()
    const events = []
    for (const {event:e,pages,index} of data) {
        const local=pages[index]?.list||[]
        const path=focus.story?.size && local.some(c=>c.code===111 && c.parameters[0]===1 && focus.story.has(c.parameters[1]))
            ? focus.storyPath?.(local,state,focus.story) : null
        const resolved=path?.match || path?.resolved
        const sourceList=resolved ? path.commands : local
        if (path?.resolved && !sourceList.some(c=>c.code>0 && c.code!==108 && c.code!==408)) continue
        const expanded=expand(sourceList,common)
        const list=expanded.length || !(path?.match || focus.cues?.has(e.id)) ? expanded : sourceList
        const source = map+'/'+e.id
        const gates = branches(list,map,e.id)
        const held = gates.filter(g=>passed(g,state))
        const pending = []
        for (let i=index+1; i<pages.length; i++) {
            const p=pages[i]
            if (![0,1,2].includes(p.trigger) || !p.list.some(c=>c.code>0)) continue
            const needs=conditions(p,map,e.id,focus.rules)
            if (needs.length) pending.push(needs)
        }
        if (held.length < gates.length) pending.push(gates)
        const replay=list.some(c=>c.code===102 && c.parameters[0]?.some?.(name=>replayPattern.test(name))) ||
            list.some(c=>c.code===201 && c.parameters[0]===0 && optional.has(c.parameters[1])) &&
            !list.some(c=>c.code===201 && c.parameters[0]===0 && !optional.has(c.parameters[1]))
        if (replay && !optional.has(map)) continue
        if (pending.length && !optional.has(map)) tasks[source]={map,pending}
        else delete tasks[source]
        if (!list.length || !e.commands || ![0,1,2].includes(e.trigger) || e.hazard) continue
        // The bridge reports the first transfer on a page even if that arm
        // cannot run. Never add such a speculative edge to the live graph.
        const destination = path ? (path.transfer ? directDoor([path.transfer],state) : null) :
            e.destination?.active === false ? null : e.destination || directDoor(list,state)
        const to = destination?.map_id
        const active = conditions(pages[index],map,e.id,focus.rules)
        // The engine selected this page. A story gate and a direct update
        // of that same quest form stronger evidence than proximity or loot.
        const milestone=path?.match || active.some(([kind,id])=>kind==='var' && focus.story?.has(id) &&
            list.some(c=>!c.indent && c.code===122 && c.parameters[0]===id && c.parameters[1]===id &&
                c.parameters[3]===0 && ((c.parameters[2]===0 && c.parameters[4]>(state.vars[id]||0)) ||
                    (c.parameters[2]===1 && c.parameters[4]>0))))
        const codes = list.map(c=>c.code)
        const groupable = !to && !codes.some(n=>[123,214,355,356,357].includes(n))
        let group
        if (groupable) {
            const fingerprint=JSON.stringify([index,e.trigger,list])
            if (!groups.has(fingerprint)) groups.set(fingerprint,[])
            group=groups.get(fingerprint)
            group.push(e.id)
        }
        const world=list.some(c=>c.code===356 && /^worldmap$/i.test(c.parameters[0]))
        const cue=focus.cues?.has(e.id)
        if (optional.has(to) && !optional.has(map)) continue
        const passage=[1,2].includes(e.trigger) && !to && list.some(c=>c.code===205 && c.parameters[0]===-1 &&
            c.parameters[1]?.list?.some(x=>x.code===37))
        events.push({...e,destination,focus,world,cue,milestone,passage,codes,pageIndex:index,requirements:gates,held:held.map(g=>g.join(':')),
            gated:active.length>0,group,
            gives:effects(list)})
    }
    const goalMaps = new Set(), missing = new Set()
    for (const task of Object.values(tasks)) {
        for (const gates of task.pending) {
            if (gates.every(g=>passed(g,state))) goalMaps.add(task.map)
            else for (const g of gates)
                if ((['item','actor','var'].includes(g[0]) || g[0]==='flag' && g[2]) && !passed(g,state)) missing.add(g[0]+'/'+g[1])
        }
    }
    const {goals,predicted}=supplies(indexData,map,state,memory,missing,events)
    const routes={...predicted,...graph}
    // A previously blocked live exit may reopen after another map or quest.
    // Only rescan dormant maps, never override active observations here.
    for (const entry of indexData) {
        if (entry.map===map || optional.has(entry.map)) continue
        if (!memory.maps?.[entry.map] && !entry.pages.some(p=>p.marker || p.world)) continue
        const active=entry.pages.findLast(p=>p.gates.every(g=>passed(g,state)))
        // A WorldMap command opens a UI. Plan through it, but never record
        // an observed edge until the ordinary menu actually transfers us.
        if (active?.world && focus.worldGoals?.length) {
            routes[entry.map]=[...new Set([...(routes[entry.map]||[]),...focus.worldGoals.filter(id=>!optional.has(id))])]
        }
        const to=active?.variable ? state.vars[active.variable] : active?.to
        if (to && !optional.has(to) && !(routes[entry.map]||[]).includes(to))
            routes[entry.map]=[...(routes[entry.map]||[]),to]
    }
    if (!goalMaps.size) for (const m of goals) goalMaps.add(m)
    for (const e of events) {
        if (e.group?.length>3) e.cluster = Math.min(...e.group)
        // A map may contain disconnected rooms. Withdraw an optimistic
        // link only when every local portal to that map has failed.
        const to=e.destination?.map_id
        if (to && to!==map && !graph[map].includes(to) &&
            !(memory.failed?.[map+'/'+e.id+'/'+eventKey(map,e)]>=2)) graph[map].push(to)
        e.routes=routes
    }
    for (const n of optional) goalMaps.delete(n)
    const explicit=new Set(focus.goals||[])
    if (explicit.size && (explicit.has(map) || Number.isFinite(distance(map,explicit,routes)))) {
        goalMaps.clear()
        for (const n of explicit) goalMaps.add(n)
    }
    return {events,goalMaps,missing}
}

function distance(start,goals,graph) {
    if (!goals.size) return Infinity
    const queue=[[start,0]],seen=new Set([start])
    for (const [map,d] of queue) {
        if (goals.has(map)) return d
        for (const n of graph[map] || []) if (!seen.has(n)) {
            seen.add(n)
            queue.push([n,d+1])
        }
    }
    return Infinity
}

// Infer a continuation only for a quest already in progress. Unseen maps
// can suggest an entrance, never authorize a choice or advance a variable.
// A blocked exit may depend on a conversation in a connected area. Store
// only the missing flag and the nearby active source, never run its script.
function unlockTasks(raw,state,map,memory,index,optional,rules,world=[]) {
    const known=memory.exitHints ||= []
    const adjacent=new Set([map])
    for (const {event,pages,index:i} of raw) {
        const door=directDoor(pages[i]?.list||[],state)
        if (door && !event.hazard) adjacent.add(door.map_id)
    }
    const needs=new Set()
    for (const {event,pages,index:i} of raw) {
        if (event.hazard || directDoor(pages[i]?.list||[],state)) continue
        for (const p of pages.slice(i+1)) {
            const to=directDoor(p.list,state)?.map_id
            if (!to || to===map || optional.includes(to) || ![0,1,2].includes(p.trigger)) continue
            const absent=conditions(p,map,event.id,rules).filter(g=>!passed(g,state))
            if (absent.length===1 && absent[0][0]==='flag') needs.add(absent[0][1])
        }
    }
    const tasks=[]
    for (const e of index) {
        if (!adjacent.has(e.map) || optional.includes(e.map)) continue
        const active=e.pages.findLast(p=>p.gates.every(g=>passed(g,state)))
        for (const flag of active?.unlocks||[]) {
            if (state.flags[flag]) continue
            const key=['unlock',flag,e.map,e.id].join('/')
            if (!known.includes(key)) {
                if (!needs.has(flag)) continue
                known.push(key)
                if (known.length>24) known.shift()
            }
            tasks.push({key,goals:[e.map],world:world.includes(e.map)?[e.map]:[],event:e.id,text:''})
        }
    }
    return tasks.slice(0,12)
}

function continuations(index,state,story,optional,world,map,blocked=[]) {
    if (!story?.size) return []
    const graph={}, steps=[]
    for (const e of index) {
        if (optional.includes(e.map)) continue
        const page=e.pages.findLast(p=>p.gates.every(g=>passed(g,state)))
        if (!page) continue
        const to=page.variable ? state.vars[page.variable] : page.to
        if (Number.isInteger(to) && to>0 && !optional.includes(to)) {
            const row=graph[e.map] ||= []
            if (!row.includes(to)) row.push(to)
        }
        if (!page.next || (e.map===map && blocked.includes(e.id))) continue
        const [id,value]=page.next
        if (story.has(id) && state.vars[id]===value && value>0 && steps.length<16)
            steps.push({key:['step',id,value,e.map,e.id].join('/'),goals:[e.map],world:[],text:'',event:e.id})
    }
    for (const step of steps) {
        const goal=new Set(step.goals)
        if (Number.isFinite(distance(map,goal,graph))) continue
        let best=Infinity
        for (const id of world) {
            const n=distance(id,goal,graph)
            if (n<best) {
                best=n
                step.world=[id]
            }
        }
    }
    return steps
}

function targets(map, events, memory, goals=new Set()) {
    const graph=events[0]?.routes||memory.graph||{}
    const distanceHere=distance(map,goals,graph)
    const result = []
    for (const e of events) {
        if (e.hazard || !e.commands || e.codes.includes(302)) continue
        const touch = e.trigger === 1 || e.trigger === 2
        if (e.trigger !== 0 && !touch) continue
        const to = e.destination?.map_id
        const via = to && to!==map && !goals.has(map) ? distance(to,goals,graph) : Infinity
        const returnPath = Number.isFinite(via) && via < distanceHere
        const focus=e.focus||{}
        if (focus.blocked?.has(e.id)) continue
        const stage=focus.stage
        const escape=focus.optional?.includes(map) && to && !focus.optional.includes(to)
        const explicit=returnPath && !!focus.goals?.some(n=>goals.has(n))
        const recent=memory.trail?.filter(t=>t.stage===stage && t.from===map && t.to===to).length||0
        const spent=to && recent>0 && !returnPath && !escape
        if (recent >= (returnPath ? 3 : 2) || (spent && recent>=1 && memory.trail?.at(-1)?.from===to)) continue
        const key = eventKey(map,e)
        const edge = to && map+'/'+to
        if ((memory.failed?.[map+'/'+e.id+'/'+key] || 0) >= 2) continue
        const crossed = memory.edges?.[edge] || 0
        if (!escape && crossed >= (returnPath ? 4 : 2)) continue
        let tries = memory.visits[key] || 0
        if (tries && !to && memory.autopilot) {
            const previous=memory.autopilot.outcomes.findLast(o=>o.map===map && o.id===e.id &&
                o.page===e.pageIndex && o.stage===stage)
            if (previous?.effect==='unchanged' && previous.inventory!==memory.autopilot.inventory) tries=0
        }
        if (!escape && tries >= (returnPath ? 4 : to ? 2 : 1)) continue
        // Prefer current quest conditions and rewards over generic conversations.
        // A page with conditional transfers can be a dialogue, not a door.
        const skillKey=[map,e.id,to||0,...(focus.mission?[focus.mission]:[])].join('/')
        const skill=memory.autopilot?.skills?.[skillKey]
        const learned=skill && skill.page===e.pageIndex ? Math.max(-80,Math.min(45,15*skill.success-30*skill.failure)) : 0
        const score = learned+(e.balloon ? 70 : 0)
            + (e.milestone?1850:0) + (escape?2500:0) + (explicit?2200:0) + (e.cue?2000:0)
            + (e.world && focus.worldGoals?.length ? 1300 : 0)
            - (spent?1200:0)
            + (focus.explore && to && !memory.maps[to] ? 180 : 0)
            + (returnPath ? 240 : 0) + (e.needed ? 200 : 0) + (e.gated ? 95 : 0)
            - (e.cluster && !e.held.length && e.requirements.length ? 190 : 0)
            - (memory.failed?.[map+'/'+e.id+'/'+key] || 0)*50
            - crossed*45
            + (e.codes.some(c => [126,127,128].includes(c)) ? 60 : 0)
            + (e.codes.some(c => [121,122,123,129].includes(c)) ? 25 : 0)
            + (e.requirements?.length ? (e.held.length === e.requirements.length ? 90 : 28) : 0)
            + (e.codes.includes(101) ? 15 : 0)
            + (to && !memory.maps[to] ? 12 : 0)
            - (to && memory.from === to ? 25 : 0)
            - (to ? Math.min(memory.maps[to] || 0,10) * 4 : 0)
            - tries * 80 - Math.min(e.distance,1000) / 100
        result.push({key, id:e.id, dialogue:e.codes.includes(101)||e.codes.includes(102),passage:e.passage,page:e.pageIndex, score, to, reason:escape?'exit':e.milestone?'milestone':e.cue?'objective':explicit?'route':e.world?'world':e.needed?'supply':returnPath?'return':'explore',action:touch?'go_to':'talk_to',
            args:touch ? {x:e.x, y:e.y} : {event_id:e.id}})
    }
    return result.sort((a,b) => b.score - a.score || a.id - b.id)
}

if (typeof module !== 'undefined' && typeof window === 'undefined') module.exports = {unlockTasks,continuations,conditions,choose, targets, analyze, passed, progressed, atlas, fitGame, readMissions, missionRoute, noteTravel, worldIndex, recoverTarget}

// Keep engine coordinates and pointer hit testing in the same coordinate system.
function fitGame(g, available) {
    if (!g?._updateRealScale || !g._updateAllElements) return
    const original=g._updateRealScale
    g._updateRealScale=function(...args) {
        original.apply(this,args)
        const [w,h]=available()
        if (w>0 && h>0 && this.width && this.height)
            this._realScale=Math.min(this._realScale, w/this.width, h/this.height,1)
    }
    g._updateAllElements()
}

const replayPattern=/memory\s*room|replay\s*(?:room|gallery)|recollection\s*room|scene\s*gallery|חדר\s*(?:ה)?זיכרונות/iu
function readMissions(system,quests,relations,vars,flags={}) {
    const texts=[]
    // YEP stores the visible objective indices as strings in some releases.
    if (quests && system?.getQuestsAvailable && system.getQuestObjectives) {
        for (const id of system.getQuestsAvailable()||[]) {
            const q=quests[id]
            if (!Array.isArray(q?.objectives)) continue
            for (const index of system.getQuestObjectives(id)||[]) {
                const status=system.getQuestObjectiveStatus?.(id,Number(index))
                if (/complete|fail/i.test(status) || system._questsObjectivesCompleted?.[id]?.some(x=>+x===+index) ||
                    system._questsObjectivesFailed?.[id]?.some(x=>+x===+index)) continue
                const text=q.objectives[index]
                if (typeof text==='string' && text.trim()) texts.push(text.slice(0,500))
            }
        }
    }
    for (const r of Array.isArray(relations)?relations:[]) {
        if (!r || (+r.phoneDisplaySwitchId>0 && !flags[r.phoneDisplaySwitchId]) ||
            !Array.isArray(r.chadNotes) || !(+r.variableId>0)) continue
        const row=r.chadNotes.find(x=>String(x?.relLevel)===String(vars[r.variableId]??0))
        if (typeof row?.note==='string' && row.note.trim()) texts.push(row.note.slice(0,500))
    }
    return [...new Set(texts)].slice(0,32)
}
function missionRoute(texts,infos,locations=new Map()) {
    const optional=[], goals=new Set()
    const words=s=>String(s).replace(/([a-z])([A-Z])/g,'$1 $2').toLowerCase().match(/[\p{L}]{3,}/gu)||[]
    const ignore=new Set('and the outside inside main new old room ground area from part with for your office floor first back north south east west'.split(' '))
    const rows=[]
    for (const [id,info] of infos.entries()) {
        if (!id || !info?.name) continue
        if (replayPattern.test(info.name)) {optional.push(id); continue}
        if (/container|cutscene|flashback|^map\d+$/i.test(info.name)) continue
        const all=words(info.name)
        const keys=all.filter(x=>!ignore.has(x))
        if (keys.length) rows.push({id,keys,size:all.length})
    }
    for (const text of texts) {
        const hint=new Set(words(locations.get(text)||text))
        const hits=rows.filter(r=>r.keys.every(x=>hint.has(x))).sort((a,b)=>b.keys.length-a.keys.length||a.size-b.size)
        for (const row of hits.slice(0,3)) if (row.size===hits[0].size && row.keys.length===hits[0].keys.length) goals.add(row.id)
    }
    return {goals:[...goals],optional}
}
// Keep traversals outside the legacy visit cache. Cosmetic switches, moving
// events and day/night changes must not erase a failed excursion.
function noteTravel(memory,from,to,stage) {
    if (!from || !to || from===to) return
    const trail=memory.trail ||= []
    trail.push({from,to,stage})
    if (trail.length>64) trail.shift()
}
function worldIndex(entries,sprites,current,goals,visits) {
    if (!Array.isArray(entries) || !Array.isArray(sprites)) return -1
    let best=-1, rank=Infinity
    for (const [i,entry] of entries.entries()) {
        if (!entry || i===current) continue
        const same=e=>e && +e['X Location']===+entry['X Location'] && +e['Y Location']===+entry['Y Location']
        const located=entry['X Location']!=null && entry['Y Location']!=null
        if (located && entries.filter(same).length!==1) continue
        const icon=located?sprites.find(s=>s && +s.x===+entry['X Location'] && +s.y===+entry['Y Location']):
            entries.length===sprites.length?sprites[i]:null
        if (!icon?.visible || icon.worldVisible===false || icon.opacity===0) continue
        if (!['ID','X','Y'].every(k=>/^\d{1,5}$/.test(entry['Map Transfer '+k]))) continue
        const id=Number(entry['Map Transfer ID'])
        if (!id || (entry['Hide Condition'] && !icon.parent)) continue
        const n=goals.indexOf(id)
        if (n>=0 && n<rank && (visits[id]||0)<2) {best=i;rank=n}
    }
    return best
}

// If the current room is exhausted, go back through a known door only
// on a shorter path to a current objective or an unexplored destination.
function recoverTarget(map,events,memory,focus) {
    const graph=memory.graph||{}, optional=new Set(focus.optional||[])
    const requested=new Set((focus.goals||[]).filter(n=>n!==map && !optional.has(n)))
    const frontier=Number.isFinite(distance(map,requested,graph)) ? requested :
        new Set(Object.values(graph).flat().filter(n=>n!==map && !optional.has(n) && !memory.maps[n]))
    const here=distance(map,frontier,graph)
    if (!Number.isFinite(here)) return
    const used=memory.detours ||= []
    const intent=[focus.stage,focus.mission||''].join(':')
    const candidates=events.filter(e=>{
        const to=e.destination?.map_id
        const reversed=memory.trail?.at(-1)?.from===to && memory.trail?.some(t=>t.stage===focus.stage && t.from===map && t.to===to)
        return to && !reversed && !optional.has(to) && distance(to,frontier,graph)<here &&
            !used.includes([intent,map,to].join('/'))
    })
    const target=targets(map,candidates,{...memory,visits:{},edges:{},trail:[]},frontier)[0]
    if (!target) return
    used.push([intent,map,target.to].join('/'))
    if (used.length>48) used.shift()
    return {...target,reason:'detour'}
}

// Keep the engine's actual page number for history and cooldowns, but never
// pass another page to the route planner. A bridge destination is only a hint.
function activeRows(events,lookup) {
    return events.flatMap(event=>{
        const ev=lookup(event.id),index=ev?._pageIndex
        if (!ev || ev._erased || !Number.isInteger(index) || index<0) return []
        const page=ev.event()?.pages?.[index]
        if (!page) return []
        const pages=[]
        pages[index]=page
        return [{event:{...event,destination:event.destination?.active===false?null:event.destination},pages,index}]
    })
}

// Rebuild numeric route summaries only from the page the engine selected.
// Legacy profiles contain inferred future requirements. Drop those predictions
// once on migration, preserving actual trips, failed attempts and objectives.
function rememberActive(memory,map,rows,common,rules) {
    if (!memory.observedPages) {
        memory.tasks={}
        memory.exitHints=[]
        memory.observedPages=[]
    }
    const events=rows.map(({event,pages,index})=>{
        const p=pages[index]
        const list=p.list.map(c=>{
            if (c.code===356 && /^worldmap$/i.test(c.parameters[0])) return {...c,parameters:[1]}
            if (c.code===108 && /^<projEffect:1>$/i.test(c.parameters[0])) return {...c,parameters:[1]}
            return c
        })
        while (list.at(-1)?.code===0) list.pop()
        return {id:event.id,pages:[{trigger:p.trigger,conditions:p.conditions,list}]}
    })
    const current=atlas({[map]:events},common,rules)
    const rowsByMap=memory.observedPages.filter(row=>row.map!==map)
    if (current.length) rowsByMap.push({map,entries:current.slice(0,128)})
    memory.observedPages=rowsByMap.slice(-48)
    return memory.observedPages.flatMap(row=>row.entries)
}
if (typeof module!=='undefined' && typeof window==='undefined')
    Object.assign(module.exports,{activeRows,rememberActive})
