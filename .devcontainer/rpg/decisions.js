'use strict'

const COSTLY = /\b(?:buy|sell|pay(?!\s+attention\b)|erase|quit|overwrite|delete|discard|purchase|comprar|vender|pagar|apagar|excluir)\b|מחוק|מחיקה|קני[יה]|לקנות|מכור|תשלום|לשלם|צא מהמשחק/iu


function langFor(text) {
    const body = String(text || '')
    if (/[\u0590-\u05FF]/u.test(body)) return 'he'
    if (/[\u3040-\u30FF]/u.test(body)) return 'ja'
    if (/[\uAC00-\uD7AF]/u.test(body)) return 'ko'
    if (/[\u4E00-\u9FFF]/u.test(body)) return 'zh'
    if (/[\u0400-\u04FF]/u.test(body)) return 'ru'
    return 'en'
}

function pace(text) {
    const body = String(text || '').trim()
    const lines = Math.max(1, body.split('\n').length)
    return Math.max(1200, Math.min(11000, 900 + body.length * 55 + (lines - 1) * 250))
}


const ROUTINE = [
    ['continue', /^(?:המשך(?: הלאה)?|הבא|הלאה|אישור|אשר|כן|בסדר|טוב|יאללה|קדימה|continue|next|ok|okay|yes|sure|proceed|go on|go ahead|done|finished)$/i],
    ['accept', /^(?:קבל|לקבל|קבלה|מסכים|הסכמה|בוודאי|עזרה|אשר קבלה|accept|take|agree|help|i accept|of course|gladly)$/i],
    ['decline', /^(?:לא|לא תודה|סרוב|סירוב|דחה|דחייה|ביטול|בינתיים לא|לא עכשיו|אולי אחר כך|אחר כך|עזוב|הישאר|לברוח|no|no thanks|not now|decline|refuse|cancel|maybe later|later|leave|stay|run away|flee|escape|never mind)$/i]
]

function kindOf(label) {
    const text = String(label || '').normalize('NFC').trim()
        .replace(/[\s\u200e\u200f]+/gu, ' ').replace(/[.!?,:;"׳״']+$/u, '').toLowerCase()
    for (const [kind, pattern] of ROUTINE) if (pattern.test(text)) return kind
    if (COSTLY.test(text)) return 'costly'
    return null
}


const SOFT = new Set([0,101,401,105,405,108,408,111,112,113,115,118,119,122,123,124,
    202,203,205,206,221,222,223,224,225,226,227,228,229,231,232,233,234,235,236,237,238,
    239,240,241,242,243,244,245,250,261,312,313,314,315,316,320,321,322,323,328,329,331,335,336,337,338,339])

function emptyEffect() {
    return {items:[], gold:0, goldUnknown:false, flags:[], party:false, harm:false,
        transfer:0, battle:false, shop:false, name:false, script:false, gameOver:false, other:[]}
}

function collectEffect(effect, c) {
    const p = c.parameters || []
    switch (c.code) {
        case 125:   // gold: [operation, operand type, value]
            if (p[1] === 0) effect.gold += p[0] === 1 ? -(p[2] || 0) : (p[2] || 0)
            else effect.goldUnknown = true
            break
        case 126: case 127: case 128:   // items, weapons, armors
            effect.items.push([p[0], p[1] === 1 ? -Math.max(1, p[2] === 0 ? (p[3] || 1) : 1) : (p[2] === 0 ? (p[3] || 1) : 1)])
            break
        case 121:   // switches: [start, end, value]
            if (p[2]!==0) break
            for (let id = p[0]; Number.isSafeInteger(id) && id <= p[1] && id-p[0]<128; id++) effect.flags.push(id)
            break
        case 129: if (p[1] === 1) effect.party = true; break   // party member removal
        case 201: effect.transfer = p[0] === 0 && Number.isInteger(p[1]) ? p[1] : -1; break
        case 301: effect.battle = true; break
        case 302: effect.shop = true; break
        case 303: effect.name = true; break
        case 311: if (p[4]) effect.harm = true; break   // HP change that may kill
        case 351: case 352: case 353: case 354: effect.gameOver = true; break   // game over, return to title
        case 355: case 356: case 357: effect.script = true; break
        default: if (!SOFT.has(c.code)) effect.other.push(c.code)
    }
}


function explain(effect) {
    if (!effect) return 'לא מנותח'
    const parts = []
    if (effect.gold < 0 || effect.goldUnknown) parts.push('הוצאת זהב')
    if (effect.items.some(([, delta]) => delta < 0)) parts.push('אובדן חפץ')
    if (effect.battle) parts.push('קרב')
    if (effect.transfer > 0) parts.push('מעבר מפה')
    if (effect.shop) parts.push('חנות')
    if (effect.name) parts.push('קלט שם')
    if (effect.script) parts.push('תוסף לא מנותח')
    if (effect.gameOver) parts.push('סיום משחק')
    if (effect.party) parts.push('שינוי הרכב קבוצה')
    if (effect.harm) parts.push('פגיעה בדמות')
    if (effect.other.length) parts.push('פעולה לא מוכרת')
    return parts.join(' · ') || 'נדרשת בדיקה'
}

function feedsRequirement(effect, wanted, goalMaps) {
    if (effect.flags.some(id => wanted.has('flag/'+id))) return true
    if (effect.items.some(([id, delta]) => delta > 0 && wanted.has('item/'+id))) return true
    return effect.transfer > 0 && goalMaps.has(effect.transfer)
}


function summary(commands) {
    const effect=emptyEffect()
    for (const c of commands) collectEffect(effect,c)
    return effect
}
const categories = {
    quest: /\b(?:accept|continue|finish|start|deliver|help|quest|mission|report back|hand in|pay attention|attend (?:a |the )?class|go to class)\b|משימ|להמשיך|המשך|לקבל|לעזור|למסור|השלם/iu,
    talk: /\b(?:ask|talk|speak|chat|listen|greet|tell me|discuss)\b|דבר|שוחח|שיחה|שאל|להקשיב/iu,
    travel: /\b(?:enter|travel|visit|head to|go to|go up|go down|upstairs|downstairs|climb|stairs|open (?:the )?door|return to|board|disembark|sail|next town)\b|להיכנס|לעבור|לעלות|לרדת|מדרגות|לנסוע|להפליג|פתח את הדלת|לפתוח את הדלת/iu,
    play: /\b(?:play|practice|train|mini.?game)\b|לשחק|לתרגל|להתאמן/iu,
    wait: /\b(?:wait|rest|pass (?:the )?time|sleep|next day)\b|להמתין|לחכות|לנוח|להעביר זמן|לישון/iu,
    battle: /\b(?:fights?|attacks?|combat|battles?)\b|קרב|להילחם|לתקוף/iu
}
const serious = /\b(?:permanent\w*|faction|ending|irreversible|forever|cannot undo|can't undo|no return|last chance|deadline|fail|betray|kill|die|death|attack|fight|destroy|sacrifice|marry|romance|break up|abandon|refuse|resign|quit|delete|erase|discard|overwrite|sell|buy|pay(?!\s+attention\b)|purchase|spend|costs?|gold|coins?|bet|wager|lose|surrender|join|comprar|pagar|vender)\b|[$€₪]|למחוק|מחיקה|לנצח|לוותר|לנטוש|להרוג|להילחם|לבגוד|בלתי הפי|אין דרך חזרה|לשלם|לקנות|למכור|זהב|להתחתן|להצטרף/iu
const normalized = s=>s.normalize('NFC').trim().replace(/\s+/gu,' ').toLowerCase()
const category = s=>Object.keys(categories).find(k=>categories[k].test(s))

function instruction(text, key) {
    if (/הימנע|להימנע|אל ת|לא רוצה|avoid/i.test(text)) key='avoid'
    else if (/העדף|תעדיף|להעדיף|prefer/i.test(text)) key='prefer'
    const kind=category(text)
    return {key,value:kind?'@'+kind:text.trim().slice(0,100)}
}

function choiceEffects(list,start,common) {
    const prompt=list?.[start]
    if (prompt?.code!==102) return null
    const marker=list[start-1]
    const loop=marker?.code===118 && marker.indent===prompt.indent &&
        list.filter(c=>c.code===118 && c.parameters[0]===marker.parameters[0]).length===1
    const branches=Array(prompt.parameters[0].length).fill(null)
    let part
    for (let i=start+1;i<list.length;i++) {
        const c=list[i]
        if (c.indent===prompt.indent && c.code===404) return branches
        if (c.indent===prompt.indent && c.code===402) {
            part=[]
            branches[c.parameters[0]]=part
        } else if (c.indent===prompt.indent && c.code===403) part=null
        else if (part && c.indent>prompt.indent) {
            if (loop && c.code===119 && c.indent===prompt.indent+1 &&
                c.parameters[0]===marker.parameters[0] && list[i+1]?.code===0) continue
            if (c.code===117) {
                const nested=common[c.parameters[0]]?.list
                if (!nested || nested.length>512) return null
                part.push(...nested)
            } else part.push(c)
        }
    }
    return null
}

function safeBranch(commands) {
    return Array.isArray(commands) && commands.every(({code,parameters:p})=>{
        if ([126,127,128].includes(code)) return p[1]===0 && p[2]===0 && p[3]>=0
        if (code===122) return p[3]!==4
        if (code===111) return p[0]!==12
        if (code===401) return !serious.test(String(p[0]))
        return [0,101,102,108,115,118,121,123,201,206,212,213,221,222,223,
            230,235,241,242,245,246,249,250,251,402,403,404,408,411,412].includes(code)
    })
}

// An explicit route preference is usable only when the selected branch
// enables precisely one positive path switch. Do not infer polarity from
// switch IDs, icon colors, party rank or the position of a choice.
function purityChoice(labels,prefs,branches,switches,prompt='') {
    if (!prefs.purity || prefs.auto===false || serious.test(prompt) || COSTLY.test(prompt) ||
        !branches || branches.length!==labels.length) return null
    const hits=[]
    for (const [i,commands] of branches.entries()) {
        const name=normalized(labels[i])
        if (!commands || commands.some(c=>c.code===401 && (serious.test(c.parameters[0]) || COSTLY.test(c.parameters[0]))) || serious.test(name) || COSTLY.test(name) ||
            (prefs.avoid||[]).some(v=>[name,'@'+category(name)].includes(normalized(v)))) continue
        const flags=commands.filter(c=>c.code===121)
        if (flags.length!==1 || commands.some(c=>![0,101,401,108,408,121,231,235,230,250].includes(c.code))) continue
        const [id,last,mode]=flags[0].parameters
        if (id!==last || mode!==0 || (flags[0].indent??1)!==1 || !Number.isSafeInteger(id)) continue
        const label=switches[id]||''
        if (/(?:^|\s)(?:purity|טוהר)$/iu.test(label) && !/lose|lost|corrupt|lack|decrease|reduce|lower|less|erase|negative|bad|drop|remove|not |no |אובדן/iu.test(label))
            hits.push(i)
    }
    return hits.length===1?hits[0]:null
}

function decide(labels,preferences,prompt,effects,goals=new Set(),wanted=new Set(),attempts=[]) {
    const manual=reason=>({index:null,reason})
    if (categories.battle.test(prompt) || serious.test(prompt) || COSTLY.test(prompt) || /purity|corrupt|טוהר|שחיתות/iu.test(prompt)) return manual('השלכה משמעותית בשאלה')
    if (!effects || labels.length!==effects.length) return manual('פעולת התוסף אינה ברורה')
    const avoid=(preferences.avoid||[]).map(normalized)
    const prefer=(preferences.prefer||[]).map(normalized)
    const names=labels.map(normalized)
    const travelLoop=names.some((s,i)=>/memory\s*room|replay\s*(room|gallery)|recollection\s*room|scene\s*gallery|חדר\s*(?:ה)?זיכרונות/iu.test(s) ||
        (attempts.includes(i) && effects[i]?.some(c=>c.code===201)))
    if (travelLoop) {
        const exits=names.flatMap((s,i)=>/^(leave|back|go back|stay|cancel|לצאת|עזוב|חזרה|להישאר)$/iu.test(s) &&
            !avoid.includes(s) && !attempts.includes(i) &&
            effects[i]?.every(c=>[0,108,115,408].includes(c.code)) ? [i]:[])
        return preferences.auto!==false && exits.length===1 && !avoid.includes('@travel') ?
            {index:exits[0],reason:'יציאה ממעבר חוזר או מחדר זיכרונות'} : manual('נדרשת בדיקה של היציאה')
    }
    // A bed menu must not spend a whole day or week while exploring.
    if (names.includes('rest') && names.some(n=>/^skip to (?:the )?(?:weekend|next day)$/.test(n))) {
        const exits=names.flatMap((n,i)=>/^(?:never ?mind|cancel|back)$/.test(n) &&
            !attempts.includes(i) && !avoid.includes(n) && effects[i]?.every(c=>[0,108,408].includes(c.code))?[i]:[])
        return preferences.auto!==false && exits.length===1 ?
            {index:exits[0],reason:'חזרה למפגשים בלי לדלג על זמן'} : manual('אין יציאה בטוחה מתפריט המנוחה')
    }
    const options=[]
    for (const [i,name] of names.entries()) {
        if (attempts.includes(i) || !name || categories.battle.test(name) || serious.test(name) || COSTLY.test(name) || !safeBranch(effects[i])) continue
        if (/corrupt|lose purity|purity\s*[-↓]|שחיתות/iu.test(name)) continue
        if (names.indexOf(name)!==names.lastIndexOf(name)) continue
        const base=name.replace(/\s*->\s*\d+$/,'')
        const yes=/^(yes|ok|sure|כן|בסדר)[.!]?$/i.test(base)
        const effect=summary(effects[i])
        const goal=feedsRequirement(effect,wanted,goals)
        const labelKind=kindOf(name)
        const kind=category(yes?prompt:base) || (effect.transfer>0?'travel':goal || labelKind==='accept'?'quest':labelKind==='continue' && !yes?'talk':null)
        if (yes && !kind || kind==='battle') continue
        if (names.filter(n=>n.replace(/\s*->\s*\d+$/,'')===base).length>1) continue
        const matches=v=>v===name || v===base || (kind && v==='@'+kind)
        if (avoid.some(matches)) continue
        // A neutral return command is useful only after exhausting a
        // recurring hub. Never infer permission to decline or end a quest.
        const dismiss=names.some(n=>/^(?:talk|speak|chat|שיחה|לדבר)$/i.test(n)) &&
            /^(?:never ?mind|back|חזרה|עזוב)$/i.test(name)
        if (dismiss && preferences.auto!==false && effects[i].every(c=>[0,108,115,235,408].includes(c.code))) {
            options.push({index:i,score:-1,reason:'סיום שיחה ללא השפעה על המשימה'})
            continue
        }
        if (attempts.length && preferences.auto!==false && /^(?:back|go back|חזרה|חזור)$/iu.test(name)
            && effects[i].every(c=>[0,108,115,408].includes(c.code))) {
            options.push({index:i,score:-1,reason:'חזרה אחרי מיצוי אפשרויות השיחה'})
            continue
        }
        const rank=prefer.findIndex(matches)
        if (rank<0 && (!kind || preferences.auto===false || /\b(?:don't|do not|stop|cancel|skip|decline|leave)\b|^לא\s/iu.test(name))) continue
        const score=rank>=0?1000-rank:goal?200:({quest:60,talk:50,travel:40,play:30,wait:20})[kind]
        options.push({index:i,score,reason:rank>=0?'העדפה אישית':'פעולה שגרתית'})
    }
    options.sort((a,b)=>b.score-a.score)
    if (!options.length && preferences.auto!==false && /^(?:options|menu|אפשרויות|תפריט)$/iu.test(normalized(prompt))) {
        const exits=names.flatMap((name,i)=>/^(?:cancel|back|go back|never ?mind|ביטול|חזרה)$/iu.test(name) &&
            !attempts.includes(i) && !avoid.includes(name) && effects[i]?.every(c=>[0,108,408].includes(c.code))?[i]:[])
        if (exits.length===1) return {index:exits[0],reason:'חזרה בטוחה מתפריט ללא שינוי'}
    }
    return options[0] || manual(attempts.length?'השיחה חזרה על עצמה':'נדרשת החלטה שלך')
}
if (typeof module!=='undefined' && typeof window==='undefined') module.exports={decide,choiceEffects,instruction,purityChoice}
