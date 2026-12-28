'use strict'
// Read only rendered sprites. Matrix coordinates are in the game's logical
// viewport and are independent of the CSS scale, pixel ratio and browser zoom.
function livePoint(sprite,width,height) {
    if (!sprite?.parent || !sprite.visible || sprite.worldVisible===false ||
        sprite.opacity===0 || sprite.worldAlpha===0 || sprite.renderable===false ||
        !sprite.bitmap?.isReady?.() || !sprite.getBounds) return
    for(let node=sprite.parent;node;node=node.parent)
        if(node.visible===false || node.alpha===0 || node.opacity===0) return
    const box=sprite.getBounds()
    const m=sprite.worldTransform
    if (!(box.width>0 && box.height>0 && box.x<width && box.y<height && box.x+box.width>0 && box.y+box.height>0) ||
        !m || ![m.tx,m.ty].every(Number.isFinite) || m.tx<0 || m.tx>=width || m.ty<0 || m.ty>=height) return
    return {x:m.tx,y:m.ty}
}
function readWorld(scene,width,height) {
    const rows=[]
    for (const [sprite,s] of (scene._locSprites||[]).entries()) {
        const pos=livePoint(s,width,height)
        if (!pos) continue
        const matches=scene._locations.flatMap((e,i)=>e && Number(e['X Location'])===+s.x &&
            Number(e['Y Location'])===+s.y?[i]:[])
        if (matches.length!==1) continue
        const index=matches[0], entry=scene._locations[index]
        if (!['ID','X','Y'].every(n=>/^\d{1,5}$/.test(entry['Map Transfer '+n]))) continue
        const id=Number(entry['Map Transfer ID'])
        if (id>0) rows.push({...pos,id,index,sprite,markers:[]})
    }
    for (const s of scene._charCurLocs||[]) {
        const pos=livePoint(s,width,height)
        if (!pos) continue
        const file=String(s.bitmap.url||s.bitmap._url||'')
        const tag=file.match(/(?:^|\/)Char(\d+)(BlankQuest|Quest)?(?:\.png_?|\.rpgmvp)?(?:[?#].*)?$/i)
        if (!tag) continue
        const matches=[]
        for(const row of rows) {
            const m=scene._locSprites[row.sprite].worldTransform
            const det=m.a*m.d-m.b*m.c
            if (!Number.isFinite(det)||!det) continue
            const dx=pos.x-row.x,dy=pos.y-row.y
            const offset=(m.d*dx-m.c*dy)/det, above=(m.a*dy-m.b*dx)/det
            if(Math.abs(above+60)>3 || Math.abs(offset)>230 || Math.abs(offset-Math.round(offset/23)*23)>3) continue
            matches.push({row,d:Math.abs(offset)})
        }
        matches.sort((a,b)=>a.d-b.d)
        if (!matches.length || matches[1]?.d===matches[0].d) continue
        const kind=!tag[2]?'presence':/^blank/i.test(tag[2])?'blank':'quest'
        matches[0].row.markers.push({kind,contact:kind==='blank'?null:Number(tag[1]),confidence:matches.length===1?1:0.75})
    }
    return rows
}
function rankWorld(rows,current,goals,seen,blocked,unavailable=[],requested=0) {
    const candidates=[]
    for (const r of rows) {
        if (r.id===current || blocked.includes(r.id) || (seen[r.id]||0)>=2) continue
        const i=goals.indexOf(r.id)
        if (i<0 && seen[r.id]) continue
        const active=r.markers.filter(m=>m.kind==='quest' && !unavailable.includes(m.contact))
        const marker=active.find(m=>m.contact===requested)||active[0]||r.markers.find(m=>m.kind==='blank')
        if (i<0 && !marker) continue
        candidates.push({...r,marker,score:(marker?60*marker.confidence:0)+(i<0?0:95-i)-(seen[r.id]||0)*75})
    }
    return candidates.sort((a,b)=>b.score-a.score)[0]
}
function questFeed(system,quests,types) {
    const rows=[],seen=new Set()
    if (!system?.getQuestObjectives || !quests) return rows
    const collect=(ids,type)=>{
        if (!Array.isArray(ids)) return
        for (const id of ids.slice(0,96)) {
            if (!/^\d+$/.test(id) || !Array.isArray(quests[id]?.objectives)) continue
            const visible=system.getQuestObjectives(id)
            if (!Array.isArray(visible)) continue
            for (const idx of visible) {
                const key='q'+id+'.'+idx
                if (!/^\d+$/.test(idx) || seen.has(key)) continue
                const status=system.getQuestObjectiveStatus?.(id,Number(idx))
                if (/^(?:complete[d]?|fail(?:ed)?|hidden)$/i.test(status) ||
                    [system._questsObjectivesCompleted,system._questsObjectivesFailed].some(a=>a?.[id]?.some(n=>+n===+idx))) continue
                const t=quests[id].objectives[idx]
                if (typeof t!=='string' || !t.trim()) continue
                rows.push({key,type,id:Number(id),index:Number(idx),status:'active',text:t.slice(0,500)})
                seen.add(key)
            }
        }
    }
    for (const type of new Set(types)) {
        try {collect(system.getTypeQuests?.('available',type),type)} catch {}
    }
    try {collect(system.getQuestsAvailable?.(),'available')} catch {}
    return rows.slice(0,64)
}
function messageFeed(system,records) {
    const result=[]
    if (!Array.isArray(system?._receivedMessages)) return result
    for(const id of new Set(system._receivedMessages.slice(-24))) {
        if (!/^\d+$/.test(id)) continue
        try {
            const m=typeof records[id]==='string'?JSON.parse(records[id]):records[id]
            if (!m) continue
            const t=m.Text||m.text||m.Message
            result.push({id:+id,text:typeof t==='string'?t.slice(0,500):'',image:!!(m['Text Image Name']||m['Preview Image Name'])})
        } catch {}
    }
    return result
}
if(typeof module!=='undefined' && typeof window==='undefined')
    module.exports={readWorld,rankWorld,questFeed,messageFeed}

function phoneEvidence(system,people) {
    const types=['Main Quest',...people.map(c=>c.name).filter(Boolean)]
    const scene=window.SceneManager?._scene
    if (scene?.constructor?.name==='Scene_PhoneMenu' && scene.getQuestTypeFromId) {
        try { types.push(scene.getQuestTypeFromId()) } catch {}
    }
    const visible=questFeed(system,window.$dataQuests,types)
    let messages=[]
    if (system?._receivedMessages?.length) {
        try {
            const params=window.PluginManager?.parameters?.('NRGL_PhoneMenu')
            messages=messageFeed(system,JSON.parse(params?.['All Text Messages']||'[]'))
        } catch {}
    }
    return {visible,messages}
}
function journalAgenda(feed,infos,destinations,hour) {
    const result={now:[],later:[]}
    for (const row of feed.visible) {
        const plan=agenda([row.text],new Map(),infos,destinations,hour)
        const timing=plan.now.length?'now':'later'
        result[timing].push({...plan[timing][0],key:row.key,journal:true})
    }
    return result
}
function markerTasks(ledger,stage,people,relations) {
    if (ledger.world?.stage!==stage) return []
    return ledger.world.markers.flatMap(({kind,map,contact})=>{
        if (kind==='presence') return []
        const person=contact && people.find(p=>p.id===Number(relations?.[contact-1]?.variableId))
        return [{key:['marker',kind,map,contact||0].join('/'),goals:[map],world:[map],
            marker:kind,text:person?.name||'',contact:person?.id}]
    })
}

// Only the next visible appointment can justify spending a period, and only
// after the planner has exhausted its legal actions. Never skip a day.
function periodKey({hour,later,flags,actors,labels,keys,mapper,common,prefs}) {
    if (prefs.auto===false || prefs.avoid?.some(v=>/^@wait$|\b(?:skip|wait|sleep)\b|להמתין|להעביר זמן/i.test(v))) return
    const next={Morning:'noon',Noon:'afternoon',Afternoon:'evening'}[hour]
    if (!next || !later.some(r=>{
        if (r.rest || !r.goals.length || /\b(not|no|never|avoid|don't|don’t|can't|if|maybe|or|tomorrow|yesterday|next day|weekend)\b|[?]|אל ת|מחר/iu.test(r.text)) return false
        const times=r.text.toLowerCase().match(/\b(morning|noon|afternoon|evening|night)\b/g)
        return times?.length===1 && times[0]===next && /\b(meet|speak|talk|go to|find|visit|come|return|class)\b/i.test(r.text)
    })) return
    if (!flags[labels.indexOf('Allow Time Skip')] || flags[labels.indexOf('In Memory')] ||
        flags[labels.indexOf('Enter Otherworld')] || actors?.some(id=>id===2||id===3)) return
    for(const [code,key] of Object.entries(mapper||{}))
        if (+code>=65 && +code<=90 && common?.[keys?.[key]]?.name==='Advance Day Period Button Click') return +code
}
if(typeof module!=='undefined' && typeof window==='undefined') module.exports.periodKey=periodKey

// Keep the short observed sequence of cutscene maps separate from actual
// landings. Only a settled map can confirm the requested destination.
function traceTransit(l,map) {
    for (const trip of [l?.trip,l?.period]) {
        if (!trip || !Number.isInteger(map) || map<1 || map===(trip.from??trip.map) || map===trip.to) continue
        const via=trip.via ||= []
        if (via.at(-1)!==map && via.length<8) via.push(map)
    }
}
function verifyTrip(l,actual,changes) {
    const trip=l.trip
    delete l.trip
    delete l.landing
    const ok=trip.to===actual && actual!==trip.from
    if (ok) l.landing={...trip,turn:l.turn}
    return {...trip,actual,ok,changes}
}
function verifyPeriod(l,after,actual,changes) {
    const {hour:before,...other}=l.period
    delete l.period
    const expected={Morning:'Noon',Noon:'Afternoon',Afternoon:'Evening'}[before]
    return {...other,before,after,actual,ok:!!expected && expected===after,changes}
}
function proofTrace(l,result) {
    const t=l.landing
    if (!t || !result.id || !result.stage || t.to!==result.map ||
        result.effect!=='milestone' || l.turn<=t.turn || l.turn-t.turn>5) return
    // Another quest can advance en route. Link the new stage only for
    // a verified change of the person identified by the visible marker.
    if (t.marker==='quest' && t.contact && result.gains?.includes('v'+t.contact)) return t
}
if(typeof module!=='undefined' && typeof window==='undefined')
    Object.assign(module.exports,{traceTransit,verifyTrip,verifyPeriod,proofTrace})
