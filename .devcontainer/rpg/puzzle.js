'use strict'
// Only the game's own keyboard binding may enter aim mode. Match a
// mouse-targeted puzzle whose configured effect is a local A switch.
function projectileTool(state,labels,common,keys,mapper,config) {
    const item=labels.indexOf('Rock Pick Up'), ready=labels.indexOf('Ready to Throw Rock')
    if (!state.flags[item] || !state.flags[labels.indexOf('Enter Otherworld')] || ready<1) return null
    const spec=String(config?.['Premade 1']||'').replace(/\s/g,'')
    const match=spec.match(/^-1,'m',\d+,(\d+),'[\w(),.-]+',\d+,'\|s\(A:on\)',\[1\],null,null,1$/)
    if (!match || Number(match[1])<2) return null
    for (const [code,symbol] of Object.entries(mapper||{})) {
        const event=common?.[keys?.[symbol]]
        if (!event || event.name!=='Ready Rock Throw' || +code<65 || +code>90) continue
        const list=event.list
        if (!list.some(c=>c.code===111 && c.parameters[0]===0 && c.parameters[1]===item) ||
            !list.some(c=>c.code===121 && c.parameters[0]===ready && c.parameters[2]===0) ||
            list.some(c=>![0,111,115,121,250,411,412].includes(c.code) ||
                c.code===121 && (c.parameters[0]!==ready || c.parameters[1]!==ready))) continue
        return {item,ready,key:+code,range:Math.min(12,+match[1]),armed:!!state.flags[ready]}
    }
    return null
}
function projectileTarget(raw) {
    const candidates=raw.filter(({event,pages,index})=>!event.hazard && event.trigger===0 &&
        pages[index]?.list.some(c=>c.code===108 && /^<projEffect:1>$/i.test(c.parameters[0])) &&
        pages.slice(index+1).some(p=>p.conditions?.selfSwitchValid && p.conditions.selfSwitchCh==='A'))
    return candidates.length===1?candidates[0].event:null
}
function verifiedHit(shot,state) {
    return !shot.initial && state.self[[shot.map,shot.id,'A'].join(',')]===true
}
if (typeof module!=='undefined' && typeof window==='undefined')
    module.exports={projectileTool,projectileTarget,verifiedHit}

function puzzlePlan(state,map,raw,focus) {
    if (preferences.auto===false || preferences.avoid?.includes('@play')) return
    const tool=projectileTool(state,$dataSystem.switches,window.$dataCommonEvents,
        window.Yanfly?.Param?.BCEList,window.Input?.keyMapper,window.PluginManager?.parameters?.('GALV_MapProjectiles'))
    if (!tool) return
    const target=projectileTarget(raw)
    if (target && state.self[[map,target.id,'A'].join(',')]) return
    const sites=indexData.filter(e=>e.map!==map && !focus.optional.includes(e.map) &&
        e.pages.some(p=>p.marker) && !state.self[[e.map,e.id,'A'].join(',')] &&
        e.pages.findLast(p=>p.gates.every(g=>passed(g,state)))?.marker).map(e=>e.map)
    if (!target && !sites.length) return
    focus.stage+='/puzzle/'+tool.item
    focus.mission='puzzle/'+tool.item
    focus.worldGoals=[]
    focus.goals=target?[map]:[...new Set(sites)]
    if (target) {
        focus.cues.add(target.id)
        focus.puzzle={tool,target}
    }
}
function aimPoint(event,tool) {
    const target=$gameMap.event(event.id)
    if (!target || target._erased || target.x!==event.x || target.y!==event.y ||
        !target._projEffects?.includes?.(1) ||
        Math.hypot(target.x-$gamePlayer.x,target.y-$gamePlayer.y)>tool.range-1) return null
    const canvas=Graphics._canvas, rect=canvas.getBoundingClientRect()
    const x=target.screenX(), y=target.screenY()-$gameMap.tileHeight()/2
    if (x<1 || y<1 || x>=Graphics.width || y>=Graphics.height ||
        $gameMap.canvasToMapX(x)!==event.x || $gameMap.canvasToMapY(y)!==event.y) return null
    const clientX=rect.left+x*rect.width/Graphics.width,clientY=rect.top+y*rect.height/Graphics.height
    if (panel.contains(document.elementFromPoint(clientX,clientY))) return null
    return {clientX,clientY,button:0,bubbles:true,cancelable:true}
}
async function pulseKey(key) {
    const args={keyCode:key,which:key,code:'Key'+String.fromCharCode(key),key:String.fromCharCode(key).toLowerCase(),bubbles:true}
    document.dispatchEvent(new KeyboardEvent('keydown',args))
    try {await call('wait',{until:'ms',ms:160})}
    finally {document.dispatchEvent(new KeyboardEvent('keyup',args))}
}
async function puzzleInput(puzzle,ledger,point,id) {
    const {tool,target}=puzzle
    const k=[id,target.id].join('/')
    const action=tool.armed?'throw':'aim'
    if (ledger.puzzleAttempt?.key===k && ledger.puzzleAttempt.action===action &&
        ledger.puzzleAttempt.turn===ledger.turn) {
        missPuzzle(ledger,{map:id,x:$gamePlayer.x,y:$gamePlayer.y},focusNow.stage,target.id)
        recover('puzzle_unconfirmed',1800)
        return
    }
    ledger.puzzleAttempt={key:k,turn:ledger.turn,action}
    status.textContent=tool.armed?'חידה · בחירת המטרה המסומנת':'חידה · כניסה למצב כיוון'
    record('plan',{map:id,id:target.id,reason:action})
    if (tool.armed) {
        const initial=$gameSelfSwitches.value([id,target.id,'A'])
        if (initial) return
        ledger.shot={map:id,id:target.id,initial}
        const canvas=Graphics._canvas
        canvas.dispatchEvent(new MouseEvent('mousemove',point))
        canvas.dispatchEvent(new MouseEvent('mousedown',{...point,buttons:1}))
        try {await call('wait',{until:'ms',ms:160})}
        finally {canvas.dispatchEvent(new MouseEvent('mouseup',point))}
    } else await pulseKey(tool.key)
    memory.steps++
    await call('wait',{until:'ms',ms:450})
}

function attemptKey(at,stage,id) {return [stage,at.map,id,at.x,at.y].join('/')}
function missPuzzle(l,at,stage,id) {
    const blocked=l.puzzleMisses ||= []
    blocked.push(attemptKey(at,stage,id))
    if (blocked.length>16) blocked.shift()
    delete l.puzzleAttempt
    delete l.shot
}
function blockedPuzzle(l,at,stage,id) {
    return !!l.puzzleMisses?.includes(attemptKey(at,stage,id))
}
if(typeof module!=='undefined' && typeof window==='undefined')
    Object.assign(module.exports,{missPuzzle,blockedPuzzle})
