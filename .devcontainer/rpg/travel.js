// A* over map tiles and travel modes. Only the first leg is executed. Replan
// against live passability after each turn, landing or map event.
async function travelLeg(map,player,goal,events,yieldFrame) {
    const width=map.width(), size=width*map.height(), directions=[2,4,6,8]
    const tile=(x,y)=>y*width+x
    const nextX=(x,d)=>map.roundXWithDirection(x,d)
    const nextY=(y,d)=>map.roundYWithDirection(y,d)
    const blocked=new Set()
    for (const e of events) {
        if (e.hazard) {
            blocked.add(tile(e.x,e.y))
            for (const d of directions) {
                const x=nextX(e.x,d), y=nextY(e.y,d)
                if (map.isValid(x,y)) blocked.add(tile(x,y))
            }
        } else if (e.id!==goal.id && [1,2].includes(e.trigger) && e.commands)
            blocked.add(tile(e.x,e.y))
    }
    const modes=[null,map.boat(),map.ship(),map.airship()]
    const current=player.vehicle() || null
    const start=modes.indexOf(current)
    if (start<0 || !map.isValid(goal.x,goal.y)) return false
    const touch=goal.trigger!==0
    const heap=[], costs=new Map()
    function push(x,y,mode,g,parent,action,direction) {
        const key=mode*size+tile(x,y)
        if (costs.has(key) && costs.get(key)<=g) return
        costs.set(key,g)
        // Prefer staying on foot on short routes. Break ties toward the goal.
        const rank=g+map.distance(x,y,goal.x,goal.y)*0.999
        let i=heap.length
        while (i && heap[(i-1)>>1].rank>rank) {
            heap[i]=heap[(i-1)>>1]
            i=(i-1)>>1
        }
        heap[i]={key,x,y,mode,g,rank,parent,action,direction}
    }
    function pop() {
        const first=heap[0], last=heap.pop()
        if (heap.length) {
            let i=0
            while (2*i+1<heap.length) {
                let child=2*i+1
                if (child+1<heap.length && heap[child+1].rank<heap[child].rank) child++
                if (heap[child].rank>=last.rank) break
                heap[i]=heap[child]
                i=child
            }
            heap[i]=last
        }
        return first
    }
    function leg(p) {
        const arrival=touch && !goal.normal_priority && p.x===goal.x && p.y===goal.y
        const path=[]
        while (p.parent) {
            path.push(p)
            p=p.parent
        }
        const total=path.length
        const first=path.pop()
        if (first.action!=='walk') return {action:first.action,direction:first.direction,
            vehicle:modes[first.mode || start]}
        let steps=1
        while (path.length && steps<12) {
            const next=path.pop()
            if (next.action!=='walk' || next.direction!==first.direction) break
            steps++
        }
        return {action:'walk',direction:first.direction,steps,arrives:arrival && total===steps}
    }
    push(player.x,player.y,start,0,null)
    let count=0
    // Limit search memory on large or disconnected maps.
    while (heap.length && costs.size<=120000 && count<160000) {
        if (++count%1024===0 && yieldFrame && !await yieldFrame()) return undefined
        const p=pop()
        if (costs.get(p.key)!==p.g) continue
        const {x,y,mode,g}=p, vehicle=modes[mode]
        if (!vehicle) {
            if (goal.aim && p.parent) {
                const dx=Math.abs(x-goal.x),dy=Math.abs(y-goal.y)
                if (dx<=goal.aim.dx && dy<=goal.aim.dy && Math.hypot(dx,dy)<=goal.aim.range)
                    return leg(p)
            }
            if (!goal.normal_priority && x===goal.x && y===goal.y)
                return p.parent && (!touch || p.parent.parent) ? leg(p) : null
            if (goal.normal_priority) for (const d of directions) {
                const a=nextX(x,d), b=nextY(y,d)
                if (a===goal.x && b===goal.y) {
                    if (p.parent) return leg(p)
                    if (touch) return blocked.has(tile(a,b)) ? false :
                        {action:'walk',direction:d,steps:1,bump:true}
                    return null
                }
                if (!touch && map.isValid(a,b) && map.isCounter(a,b) &&
                    nextX(a,d)===goal.x && nextY(b,d)===goal.y) return p.parent ? leg(p) : null
            }
            if (modes[3].pos(x,y)) push(x,y,3,g+5,p,'board',0)
        } else if (mode===3 && vehicle.isLandOk(x,y,2)) push(x,y,0,g+5,p,'land',2)
        for (const d of directions) {
            const a=nextX(x,d), b=nextY(y,d)
            if (!map.isValid(a,b) || blocked.has(tile(a,b))) continue
            if (!vehicle && !modes[3].pos(x,y)) {
                const board=modes[2].pos(a,b) ? 2 : modes[1].pos(a,b) ? 1 : 0
                if (board) push(a,b,board,g+5,p,'board',d)
            }
            if (vehicle && mode!==3 && vehicle.isLandOk(x,y,d))
                push(a,b,0,g+5,p,'land',d)
            if (costs.get(mode*size+tile(a,b))<=g+1) continue
            // Future modes are predictions. Never switch the real player into
            // a hypothetical vehicle or move it to probe a possible landing.
            const pass=mode===start ? player.canPass(x,y,d) : mode===3 ||
                ((vehicle ? vehicle.isMapPassable(x,y,d) :
                  map.isPassable(x,y,d) && map.isPassable(a,b,10-d)) &&
                 !player.isCollidedWithCharacters(a,b))
            if (pass) push(a,b,mode,g+1,p,'walk',d)
        }
    }
    return false
}

// Engine actions start the normal follower gathering, takeoff and landing
// sequences. A timed bridge job lets frames run even with FreezeWhileThinking.
function useVehicle(map,player,leg) {
    if (!player.canMove() || player.isMoving()) return false
    const {vehicle,direction}=leg
    if (direction) player.setDirection(direction)
    if (direction && player.direction()!==direction) return false
    if (leg.action==='land')
        return player.vehicle()===vehicle && vehicle.isLandOk(player.x,player.y,direction) &&
            player.getOffVehicle()
    if (player.isInVehicle()) return false
    const x=map.roundXWithDirection(player.x,direction), y=map.roundYWithDirection(player.y,direction)
    const actual=map.airship().pos(player.x,player.y) ? map.airship() :
        map.ship().pos(x,y) ? map.ship() : map.boat().pos(x,y) ? map.boat() : null
    return actual===vehicle && player.getOnVehicle()
}
if (typeof module!=='undefined' && typeof window==='undefined') module.exports={travelLeg,useVehicle}
