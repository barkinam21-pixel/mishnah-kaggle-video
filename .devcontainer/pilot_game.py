"""Shortest route through a small static choice graph. No script execution or external links."""
from collections import deque
from html.parser import HTMLParser
import re
import hashlib

ID = r'[A-Za-z_][A-Za-z_0-9]{0,63}'


def add_node(graph, name):
    if not re.fullmatch(ID, name) or name in graph or len(graph) >= 256:
        raise ValueError('node')
    graph[name] = []
    return name


class Sections(HTMLParser):
    """One section per scene. Choices are plain in-page anchors."""
    def __init__(self):
        super().__init__()
        self.graph = {}
        self.node = self.target = None

    def handle_starttag(self, tag, attrs):
        if tag in ('html','body','main','p','h1','h2','br') and not attrs and not self.target:
            return
        if tag=='section' and not self.node and len(attrs)==1 and attrs[0][0]=='id':
            self.node = add_node(self.graph, attrs[0][1] or '')
        elif tag=='a' and self.node and not self.target and len(attrs)==1 and attrs[0][0]=='href':
            href = attrs[0][1] or ''
            if not re.fullmatch('#'+ID, href):
                raise ValueError('link')
            self.target, self.text = href[1:], ''
        else:
            raise ValueError('unsupported HTML')

    def handle_data(self, data):
        if self.target:
            self.text += data

    def handle_endtag(self, tag):
        if tag=='a' and self.target and self.text.strip():
            self.graph[self.node].append((' '.join(self.text.split()), self.target))
            self.target = None
        elif tag=='section' and self.node and not self.target:
            self.node = None
        elif tag not in ('html','body','main','p','h1','h2','br'):
            raise ValueError('unbalanced HTML')


def renpy(text):
    graph = {}
    state = 'end'
    for line in text.splitlines():
        if not line.strip() or line.lstrip().startswith('#'):
            continue
        label = re.fullmatch(r'label ('+ID+r'):', line)
        if label and state in ('end','more'):
            node = add_node(graph, label[1])
            state = 'scene'
        elif state=='scene' and line=='    menu:':
            state = 'choice'
        elif state=='scene' and line=='    return':
            state = 'end'
        elif state=='scene' and re.fullmatch(r'    "[^"]+"', line):
            continue
        elif state in ('choice','more') and re.fullmatch(r'        "[^"]+":', line):
            title = line.strip()[1:-2]
            state = 'target'
        elif state in ('scene','target') and re.fullmatch(('    ' if state=='scene' else '            ')+'jump '+ID,line):
            target = line.split()[-1]
            graph[node].append((title if state=='target' else '→ '+target,target))
            state = 'more' if state=='target' else 'end'
        else:
            raise ValueError('unsupported RenPy')
    if state not in ('more','end'):
        raise ValueError('unfinished scene')
    return graph


def plan(text, kind, goal, start='start', avoid=None):
    if len(text.encode()) > 32000:
        raise ValueError('size')
    if kind=='html':
        parser = Sections()
        parser.feed(text)
        parser.close()
        if parser.node:
            raise ValueError('unfinished section')
        graph = parser.graph
    elif kind=='rpy':
        graph = renpy(text)
    else:
        raise ValueError('format')
    if 'start' not in graph or any(dst not in graph for edges in graph.values() for _,dst in edges):
        raise ValueError('missing node')
    if start not in graph or (avoid is not None and (avoid not in graph or avoid==start)):
        raise ValueError('unknown or excluded current location')
    pending = deque([(start,[])])
    seen = {start,avoid}
    while pending:
        node,path = pending.popleft()
        if node==goal:
            return path
        for title,dst in graph[node]:
            if dst not in seen:
                seen.add(dst)
                pending.append((dst,path+[title]))
    raise ValueError('unreachable')


def route(root, prompt, db=None):
    match=re.fullmatch(r'/play ((?:[a-f0-9]{8}-)?input-[\w.-]+\.(rpy|html)\.txt) ('+ID+r')(?: from ('+ID+r'))?(?: avoid ('+ID+r'))?',prompt.strip())
    if not match:
        return 'למסלול מקומי יש לצרף קובץ משחק דרך קבצים ולבחור תכנון מסלול.'
    name,kind,goal,reported,avoid = match.groups()
    try:
        path=root/name
        if root.is_symlink() or path.is_symlink() or not path.is_file() or path.stat().st_size>32000:
            raise ValueError('file')
        text=path.read_text(encoding='utf-8')
        start=reported or 'start'
        if db is not None:
            db.execute('''create table if not exists pilot_games(chat text,file text,digest text,current text,
                primary key(chat,file,digest))''')
            key=(root.name,name,hashlib.sha256(text.encode()).hexdigest())
            saved=db.execute('select current from pilot_games where chat=? and file=? and digest=?',key).fetchone()
            if saved and not reported:start=saved[0]
        choices=plan(text,kind,goal,start,avoid)
        if db is not None and reported:
            db.execute('insert or replace into pilot_games values(?,?,?,?)',(*key,start))
        if not choices:return 'המיקום שדווח כבר נמצא ביעד '+goal
        return ('מסלול סטטי מ־'+start+' אל '+goal+' · המשחק לא הופעל.\n'+
                '\n'.join(f'{i}. {title}' for i,title in enumerate(choices,1)))
    except (OSError,ValueError,AssertionError):
        return 'לא נמצא מסלול סטטי מאומת. נתמכים תפריטי jump פשוטים או קישורי HTML פנימיים בין מקטעים, ללא תנאים או סקריפטים.'

# OFFLINE RPG READER · one source for the sandboxed in-app reader and standalone HTML.
RPG_READER=r"""<!doctype html>
<html lang="he" dir="rtl">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'; connect-src 'none'">
<title>Hermes · מדריך המשחק</title>
<style>
:root{color-scheme:dark;--bg:#0e171c;--panel:#15242b;--ink:#ecf3ed;--sub:#b3c8cb;--line:#30454c;--green:#8de4bc;--accent:#facd88;--button:#10281e}
@media(prefers-color-scheme:light){:root{color-scheme:light;--bg:#f3f7f5;--panel:#fff;--ink:#122f31;--sub:#455d62;--line:#c7d8d0;--green:#086747;--accent:#8c4c05;--button:white}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font:17px/1.55 system-ui,Arial,sans-serif;overflow-wrap:anywhere}
main{max-width:920px;margin:auto;padding:clamp(14px,4vw,36px)}
header,.row{display:flex;align-items:center;justify-content:space-between;gap:10px;flex-wrap:wrap}
header{border-bottom:1px solid var(--line);padding-bottom:16px;font-weight:650}
.brand{letter-spacing:-.6px;font:bold 24px Georgia,serif}small,summary,#status,.help{color:var(--sub);font-size:15px}#badge{color:var(--green);font-size:14px}
h1{font-size:clamp(29px,5vw,43px);line-height:1.2;margin:22px 0 10px}p{margin:6px 0}
button,input,select{font:inherit;padding:11px 15px;min-height:47px;max-width:100%;border:1px solid var(--line);border-radius:13px;background:var(--panel);color:var(--ink)}
button,select,summary{cursor:pointer}button{font-weight:650}button:hover{border-color:var(--green)}button:disabled{opacity:.55;cursor:progress}
.primary{background:var(--green);color:var(--button);border-color:transparent}
:focus-visible{outline:3px solid var(--accent);outline-offset:4px}
.actions{display:flex;gap:10px;flex-wrap:wrap;margin:18px 0 12px}
#status{min-height:1.6em}#status:empty{display:none}#status.error{color:var(--accent)}
#scene{width:min(100%,360px);margin:15px auto 0;display:block}
#summary{color:var(--green);font-weight:650}
#workspace{margin-top:12px}#question{display:flex;gap:9px;margin-top:18px}input[type=search]{flex:1;min-width:0;background:var(--bg)}
#answer{white-space:pre-wrap;line-height:1.78;margin:16px 0 12px;direction:rtl;text-align:start}
section{padding:clamp(14px,3vw,24px);background:var(--panel);border:1px solid var(--line);border-radius:20px;margin-top:15px}
h2{margin:0;font-size:22px}section .row{align-items:baseline}#save,#reset{background:none;font-size:15px}
details{margin:14px 0}summary{padding:10px 0}
#options{display:grid;grid-template-columns:1fr 1fr;gap:10px}label{display:grid;gap:6px;font-size:15px;min-width:0}
footer{border-top:1px solid var(--line);margin-top:24px;padding-top:12px}
@media(max-width:520px){main{padding:14px}.actions button{flex:1;min-width:125px}#options{grid-template-columns:1fr}#question{flex-wrap:wrap}#ask{min-width:68px}#query{font-size:16px;padding:10px}}
[hidden]{display:none!important}
</style>
</head>
<body><main>
<header><span class="brand" lang="en">Hermes</span><span id="badge">RPG Maker · MV / MZ</span></header>
<div id="intro">
<svg id="scene" viewBox="0 0 380 115" aria-hidden="true" fill="none" stroke-linejoin="round" stroke-linecap="round">
<path d="M28 85C55 99 112 102 137 65S200 9 227 49 257 110 300 78" stroke="var(--green)" stroke-width="2" stroke-dasharray="3 7"/>
<g stroke="var(--sub)" stroke-width="2"><path d="M40 70L70 18 103 70ZM78 31L95 12 130 70H111M58 38L66 47 72 40 81 45M33 70h79"/>
<path d="M287 77V27h9v10h10V27h10v50M316 49h21m-14 28V33h10v9h9v-9h10v44M276 77h85M298 77V62a5 5 0 0 1 10 0v15"/></g>
<path d="M195 51l14 19-14 20-14-20z" stroke="var(--accent)" stroke-width="2.5"/><circle cx="195" cy="70" r="4" fill="var(--accent)"/>
<circle cx="27" cy="85" r="5" fill="var(--green)"/></svg>
<h1>לאן ממשיכים במשחק?</h1>
<p class="help">בחרו את תיקיית <bdi>data</bdi> או <bdi>www/data</bdi> של המשחק. אפשר גם לבחור כמה קובצי JSON יחד. הנתונים נשארים במכשיר.</p>
<div class="actions">
<button class="primary" id="pick">בחירת תיקייה</button><button id="multi">בחירת קבצים</button><button id="demo">ניסוי עם משחק לדוגמה</button>
<input hidden type="file" multiple webkitdirectory id="folder"><input hidden type="file" multiple accept=".json" id="files">
</div>
<details><summary>אילו קבצים צריך?</summary><p class="help">בחרו את System.json, את MapInfos.json ואת קובצי Map001.json ושאר המפות. כדי לזהות חפצים ואירועים משותפים בחרו גם את Items.json ואת CommonEvents.json. אפשר לקרוא מפה אחת לחיפוש בלבד. קובצי שמירה, תוספים, תמונות וסקריפטים אינם נקראים.</p></details>
</div>
<p role="status" id="status"></p>
<div id="workspace" hidden>
<div class="row"><h2 id="title"></h2><button id="reset">החלפת משחק</button></div>
<p id="summary"></p>
<div id="question"><input type="search" id="query" aria-label="שאלה על המשחק" maxlength="160" placeholder="לאן להגיע או מה למצוא?" required><button class="primary" id="ask">שאל</button></div>
<details id="settings"><summary>תכנון מסלול לפי מיקום ויעד</summary>
<div id="options"><label>מתחילים במפה<select id="start"></select></label><label>רוצים להגיע אל<select id="goal"></select></label></div>
<div class="actions"><button id="plan" class="primary">מציאת מסלול</button><button id="inspect">אירועים במפת ההתחלה</button></div>
<p class="help">התחלה במפה אחרת מניחה חפצים, מתגים ומשתנים של משחק חדש. המדריך לא קורא את השמירה שלכם.</p></details>
<section><div class="row"><h2 id="heading">מדריך משחק</h2><button id="save">הורדה כטקסט ↓</button></div><div role="region" aria-live="polite" id="answer"></div>
<p class="help" id="limits">הניתוח מבוסס על אירועים בקובצי המשחק. הוא מניח שאפשר להגיע לאירוע במפה. קירות, קרבות, תזמון ותוספים עשויים לשנות את התוצאה בפועל.</p></section>
</div>
<footer><small>ניתוח מקומי בלבד · אין העלאה, קריאה למודל או הפעלת קוד מהמשחק. סגירת הדף מנקה את הניתוח.</small></footer>
</main>
<script>
'use strict'
const $=id=>document.getElementById(id)
const clean=(s,n=120)=>typeof s==='string'?s.replace(/[\u0000-\u001f\u007f\u202a-\u202e\u2066-\u2069]/g,' ').trim().slice(0,n):''
const norm=s=>clean(s,500).normalize('NFKC').toLowerCase().replace(/[\u0591-\u05c7]/g,'').replace(/[^\p{L}\p{N}]+/gu,' ').trim()
const valid=n=>Number.isSafeInteger(n)&&n>0&&n<100000
const array=x=>Array.isArray(x)?x:[]
const code=n=>'Map'+String(n).padStart(3,'0')
const stop=()=>{throw Error('unsupported')}
const num=n=>Number.isSafeInteger(n)&&Math.abs(n)<=99999999?n:stop()
const id=n=>valid(n)?n:stop()
const cap=(n,hi)=>num(n)>=0&&n<=hi?n:stop()
const label=(tbl,k)=>clean(tbl?.[k]?.name)||'#'+k
let game=null,loadId=0,guide=null
const mapName=k=>game.maps.get(k)?.name||code(k)
const itemName=k=>label(game.items,k)
const switchName=k=>clean(game.sys.switches?.[k])||'מתג '+k
const variableName=k=>clean(game.sys.variables?.[k])||'משתנה '+k
function report(text,err=false){$('status').textContent=text;$('status').classList.toggle('error',err)}
function result(title,lines){$('heading').textContent=title;$('answer').textContent=lines.join('\n').slice(0,20000)}
function description(row){
 const [a,b,c,d,e]=row.parameters
 switch(row.code){
 case 101:return clean(row.parameters[4])
 case 401:case 405:return clean(a,350)
 case 102:return 'בחירה · '+array(a).slice(0,12).map(s=>clean(s)).join(' / ')
 case 111:return ({0:'מתג '+switchName(b)+(c===0?' פעיל':' כבוי'),1:variableName(b)+' '+(['=','≥','≤','>','<','≠'][e]||'?')+' '+(c===0?d:variableName(d)),2:'מתג מקומי '+clean(b),8:'נדרש '+itemName(b)})[a]||'תנאי נוסף'
 case 117:return 'אירוע משותף · '+label(game.common,a)
 case 121:return switchName(a)+(c===0?' מופעל':' מכובה')
 case 122:return 'עדכון '+variableName(a)
 case 126:return (b===0?'קבלת ':'מסירת ')+itemName(a)
 case 201:return 'מעבר אל '+(a===0?mapName(b):'יעד לפי משתנה')
 case 301:return 'קרב'
 case 355:case 356:case 357:return 'סקריפט או תוסף שלא הופעל'
 default:return ''
 }
}
function pageNeeds(c){
 const needs=[]
 for(const k of ['switch1','switch2'])if(c[k+'Valid'])needs.push(switchName(c[k+'Id']))
 if(c.itemValid)needs.push(itemName(c.itemId))
 if(c.variableValid)needs.push(variableName(c.variableId)+' ≥ '+c.variableValue)
 if(c.actorValid)needs.push('דמות '+c.actorId)
 if(c.selfSwitchValid)needs.push('מתג מקומי '+clean(c.selfSwitchCh))
 return needs
}
function sourceLabel(m,e,p){return 'מפה '+code(m)+' · '+(clean(e.name)||'אירוע')+' #'+e.id+' · עמוד '+(p+1)+' · \u2066('+e.x+',\u00a0'+e.y+')\u2069'}
function indexGame(data){
 const maps=new Map(),sys=data.system||{},info=data.mapinfos||[]
 const common=data.commonevents||[],items=data.items||[]
 if(!Array.isArray(common)||common.length>100000||items.length>100000||!Array.isArray(items)||!Array.isArray(info)||!sys||typeof sys!=='object'||Array.isArray(sys))stop()
 if(sys.switches!=null&&(!Array.isArray(sys.switches)||sys.switches.length>100000))stop()
 if(sys.partyMembers!=null&&(!Array.isArray(sys.partyMembers)||sys.partyMembers.length>1000))stop()
 let events=0,lines=0,automatic=false
 function validate(list){
   if(!Array.isArray(list)||list.length>12000||(lines+=list.length)>180000)stop()
   for(const r of list){
     if(!r||!Number.isInteger(r.code)||!Array.isArray(r.parameters)||!Number.isInteger(r.indent)||r.indent<0||r.indent>40)stop()
   }
 }
 for(const ev of common)if(ev){validate(ev.list);if(ev.trigger)automatic=true}
 for(const [key,obj] of Object.entries(data)){
   if(!/^map\d+$/.test(key))continue
   const k=+key.slice(3)
   if(!valid(k)||maps.has(k)||!Array.isArray(obj?.events))stop()
   const es=obj.events.filter(Boolean)
   if((events+=es.length)>20000)stop()
   const known=new Set()
   for(const ev of es){
     if(!valid(ev.id)||known.has(ev.id)||!Array.isArray(ev.pages)||ev.pages.length>100)stop()
     known.add(ev.id)
     num(ev.x);num(ev.y)
     for(const p of ev.pages){
       if(!p.conditions||typeof p.conditions!=='object'||Array.isArray(p.conditions))stop()
       validate(p.list)
       if(p.trigger===3||p.trigger===4)automatic=true
     }
   }
   maps.set(k,{id:k,name:clean(obj.displayName)||clean(info[k]?.name)||code(k),alias:clean(info[k]?.name),events:es})
 }
 if(!maps.size)throw Error('maps')
 const engine=sys.advanced&&typeof sys.advanced==='object'?'MZ':sys.gameTitle?'MV כנראה':'MV / MZ'
 const start=maps.has(sys.startMapId)?sys.startMapId:null
 return {maps,sys,items,common,events,engine,start,automatic}
}
async function readFiles(files){
 const turn=++loadId
 report('קורא את קובצי הנתונים במכשיר…')
 try{
   const picked=Array.from(files).filter(f=>/^(System|Items|MapInfos|CommonEvents|Map\d{3,5})\.json$/i.test(f.name))
   if(!picked.length||picked.length>1050||picked.reduce((s,f)=>s+f.size,0)>80000000)throw Error('size')
   const data=Object.create(null)
   for(const f of picked){
     if(turn!==loadId)return
     const key=f.name.slice(0,-5).toLowerCase()
     if(key in data)throw Error('duplicate')
     if(f.size>12000000)throw Error('size')
     const raw=JSON.parse(await f.text())
     if(/^map\d+$/.test(key))data[key]={events:raw.events,displayName:raw.displayName}
     else data[key]=raw
   }
   if(turn===loadId)openGame(data)
 }catch(e){
   if(turn===loadId)report(({size:'בחרו קובצי נתונים עד 80MB יחד ו־12MB לקובץ, כולל מפה אחת לפחות.',duplicate:'נמצאו מפות או קבצים כפולים. בחרו תיקיית נתונים של משחק אחד.',maps:'יש לבחור לפחות מפה אחת, למשל Map001.json.'})[e.message]||'לא ניתן לקרוא את מבנה הנתונים. נדרשים קובצי JSON תקינים של MV או MZ.',true)
 }
}
// Evaluate only known event operations. Unmodelled branches never become shortcuts.
function value(s,k){return s.flags.get(k)||0}
const sw=k=>'s'+id(k),vr=k=>'v'+id(k),it=k=>'i'+id(k)
function self(m,e,ch){return /^[ABCD]$/.test(ch)?'l'+m+'/'+e.id+'/'+ch:stop()}
function active(c,s,m,e){
 for(const key of ['switch1','switch2'])if(c[key+'Valid']&&!value(s,sw(c[key+'Id'])))return false
 if(c.variableValid&&value(s,vr(c.variableId))<num(c.variableValue))return false
 if(c.selfSwitchValid&&!value(s,self(m,e,c.selfSwitchCh)))return false
 if(c.itemValid&&!value(s,it(c.itemId)))return false
 if(c.actorValid&&(!Array.isArray(game.sys.partyMembers)?stop():!game.sys.partyMembers.includes(id(c.actorId))))return false
 return true
}
function branch(p,s,m,e){
 const [kind,k,op,rhs,cmp]=p
 if(kind===0)return value(s,sw(k))===1-cap(op,1)
 if(kind===2)return value(s,self(m,e,k))===1-cap(op,1)
 if(kind===8)return value(s,it(k))>0
 if(kind===4&&op===0&&Array.isArray(game.sys.partyMembers))return game.sys.partyMembers.includes(id(k))
 if(kind===1){
   const a=value(s,vr(k)),b=cap(op,1)===0?num(rhs):value(s,vr(rhs))
   return [a===b,a>=b,a<=b,a>b,a<b,a!==b][cap(cmp,5)]
 }
 stop()
}
function assign(s,k,n){
 if(s.flags.size>90)stop()
 if(num(n)===0)s.flags.delete(k);else s.flags.set(k,n)
}
function mutate(row,s,m,e,notes){
 const [a,b,c,d,f]=row.parameters
 if(row.code===121||row.code===122){
   if(id(b)-id(a)>32||b<a)stop()
   const x=row.code===121?1-cap(c,1):cap(d,1)===0?num(f):value(s,vr(f))
   for(let k=a;k<=b;k++){
     if(row.code===121){assign(s,sw(k),x);if(k===a)notes.push(switchName(k)+(x?' הופעל':' כובה'))}
     else{
       const v=value(s,vr(k))
       const n=[x,v+x,v-x,v*x,Math.floor(v/x),v%x][cap(c,5)]
       assign(s,vr(k),n)
       if(k===a)notes.push(variableName(k)+' = '+n)
     }
   }
 }else if(row.code===123)assign(s,self(m,e,a),1-cap(b,1))
 else if(row.code===126){
   const n=(cap(b,1)===0?1:-1)*(cap(c,1)===0?num(d):value(s,vr(d)))
   assign(s,it(a),Math.min(99,Math.max(0,value(s,it(a))+n)))
   notes.push((n>0?'קבלת ':'מסירת ')+itemName(a))
 }else if(row.code===201){
   const target=cap(a,1)===0?b:value(s,vr(b))
   if(!game.maps.has(id(target)))stop()
   s.map=target
   notes.push('מעבר אל '+mapName(target))
 }else stop()
}
const presentation=new Set([0,135,137,221,222,223,224,225,231,232,233,234,235,101,401,105,405,108,408,230,241,242,245,246,249,250,251])
function execute(m,e,p,initial,stats){
 const copies=[{map:m,flags:new Map(initial.flags),notes:[],stack:[{list:p.list,pc:0,end:p.list.length}]}]
 const outcomes=[]
 while(copies.length){
   const s=copies.pop()
   try{
     while(s.stack.length){
       stats.tick()
       const top=s.stack.at(-1)
       if(top.pc>=top.end){s.stack.pop();continue}
       const row=top.list[top.pc++],k=row.code,args=row.parameters
       if(presentation.has(k))continue
       if(s.stack.length>24||s.notes.length>48)stop()
       if(k===115){
         while(s.stack.length&&!s.stack.pop().common){}
         continue
       }
       if(k===117){
         const n=id(args[0]),ce=game.common[n]
         if(!ce||s.stack.some(f=>f.common===n)){
           stats.issues.add(!ce?'אירוע משותף חסר · #'+n:'הפניה מעגלית · '+label(game.common,n))
           stop()
         }
         s.notes.push('אירוע משותף · '+label(game.common,n))
         s.stack.push({list:ce.list,pc:0,end:ce.list.length,common:n})
       }else if(k===111||k===102){
         const list=top.list,parts=[]
         const close=k===111?412:404
         if(k===111)parts.push({at:top.pc})
         let closed=false
         while(top.pc<top.end){
           stats.tick()
           const i=top.pc++,r=list[i]
           if(r.indent>row.indent)continue
           if(r.indent<row.indent)stop()
           if(parts.length)parts.at(-1).end=i
           if(r.code===close){closed=true;break}
           if(k===111?r.code!==411||parts.length!==1:r.code!==402&&r.code!==403)stop()
           parts.push({at:i+1,row:r})
           if(parts.length>16)stop()
         }
         if(!closed)stop()
         if(k===111){
           if(args[0]===12)stats.issues.add('סקריפט תנאי שלא הופעל · '+code(m)+' #'+e.id)
           const yes=branch(args,s,m,e),part=parts[yes?0:1]
           s.notes.push(description(row)+(yes?' ✓':' · אחרת'))
           if(part)s.stack.push({list,pc:part.at,end:part.end})
         }else{
           if(!parts.length||!Array.isArray(args[0])||copies.length+parts.length>64)stop()
           for(const part of parts){
             const cancel=part.row.code===403
             if(cancel&&args[1]!==-2)continue
             const choice=cancel?'ביטול':clean(args[0][cap(part.row.parameters[0],15)])
             if(!choice)stop()
             const stack=s.stack.map(f=>({...f}))
             stack.push({list,pc:part.at,end:part.end})
             copies.push({map:s.map,flags:new Map(s.flags),notes:[...s.notes,'בחירה · '+choice],stack})
           }
           s.fork=true
           break
         }
       }else{
         if([355,356,357].includes(k))stats.issues.add('סקריפט או תוסף שלא הופעל · '+code(m)+' #'+e.id)
         if(k===201&&args[0]===0&&valid(args[1])&&!game.maps.has(args[1]))stats.issues.add('מפה חסרה · '+code(args[1]))
         mutate(row,s,m,e,s.notes)
       }
     }
     if(!s.fork){if(outcomes.length>=128)throw stats;outcomes.push(s)}
   }catch(err){if(err===stats)throw err;stats.skipped++}
 }
 return outcomes
}
function stateKey(s){return s.map+'|'+JSON.stringify([...s.flags].sort(([a],[b])=>a<b?-1:a>b?1:0))}
// A blocking autorun must finish before player-initiated pages can run.
// A concurrent or cyclic game is not resolved by inventing a user action.
function enabledPages(m,state,stats){
 const manual=[],auto=[]
 for(const e of game.maps.get(m).events){
   stats.tick()
   let pi=e.pages.length-1
   try{while(pi>=0&&!active(e.pages[pi].conditions,state,m,e))pi--}
   catch{stats.skipped++;if(e.pages.some(p=>p.trigger===3))return [];continue}
   if(pi<0)continue
   const page=e.pages[pi]
   if(page.trigger===3)auto.push({e,pi,page})
   else if([0,1,2].includes(page.trigger))manual.push({e,pi,page})
   else stats.skipped++
 }
 if(auto.length>1){
   stats.issues.add('קיימים כמה אירועים אוטומטיים פעילים במפה '+code(m)+'. סדר ההפעלה לא הוכרע.')
   stats.skipped++
   return []
 }
 return auto.length?auto:manual
}
// A script index is useful even when a plugin makes state simulation unsound.
function flow(){
 const m=game.maps.get(+$('start').value)
 if(!m)return result('חסרה נקודת התחלה',['בחרו מפה בתכנון המסלול.'])
 const lines=['סדר הפקודות בקבצים בלבד. תנאים, הסתעפויות ותוספים עשויים לשנות מה מתרחש במשחק.']
 let left=10000,taken=0,cut=false
 const calls=new Set()
 function trace(list,depth){
   for(let i=0;i<list.length;i++){
     if(--left<0||taken>=70){cut=true;return}
     const r=list[i],a=r.parameters[0],b=r.parameters[1]
     if(![102,111,117,125,126,201,301,355,356,357,402,403,411].includes(r.code))continue
     let msg=description(r)
     if(r.code===201&&a===0&&valid(b))msg+=' · '+code(b)
     if(r.code===402)msg='בבחירה · '+clean(b)
     if(r.code===403)msg='בביטול'
     if(r.code===411)msg='אחרת'
     if(r.code===125)msg='שינוי בכסף'
     if(r.code===117&&valid(a))msg+=' · #'+a
     lines.push('  '.repeat(Math.min(5,depth+r.indent))+'פקודה '+(i+1)+' · '+msg)
     taken++
     if(r.code===117&&valid(a)&&game.common[a])calls.add(a)
   }
 }
 for(const e of m.events){
   for(let i=0;i<e.pages.length;i++){
     if(cut||taken>=70){cut=true;break}
     const page=e.pages[i]
     if(page.trigger!==3)continue
     const tests=pageNeeds(page.conditions)
     lines.push(sourceLabel(m.id,e,i)+' · אוטומטי'+(tests.length?' · דרוש '+tests.join(' + '):''))
     taken++
     trace(page.list,0)
   }
   if(cut)break
 }
 if(!taken)lines.push('אין אירועי פתיחה אוטומטיים במפה הזאת. אפשר לעיין בכל האירועים דרך תכנון המסלול.')
 // Show called-event detail only after the direct opening transitions.
 for(const n of calls){
   if(cut||taken>=70){cut=true;break}
   lines.push('אירוע משותף · '+label(game.common,n)+' #'+n)
   taken++
   trace(game.common[n].list,1)
 }
 if(cut)lines.push('הוצג חלק מהפקודות בלבד.')
 result('אירועי עלילה · '+m.name,lines)
}
function follow(mode){
 if(!guide)return result('אין מסלול פעיל',['בקשו רמז עם שם היעד או בחרו מסלול חדש.'])
 const {goal,steps,full,warning}=guide
 if(mode==='full')return result('מסלול מוצע · '+goal,full)
 if(mode==='next'&&guide.index+1>=steps.length)return result('זה הצעד האחרון במסלול',['אפשר לבקש ״למה״ או ״מסלול מלא״.'])
 if(mode==='next')guide.index++
 const step=steps[guide.index]
 const lines=[mode==='why'?step:step.split('\n')[0]]
 if(warning)lines.push(warning)
 lines.push('אפשר לשאול ״למה?״ כדי לראות את פרטי הצעד, ״מה הצעד הבא?״ או ״מסלול מלא״.')
 return result('רמז '+(guide.index+1)+' · '+goal,lines)
}
function solve(kind,target,hint=false){
 guide=null
 const start=+$('start').value
 if(!game.maps.has(start))return result('חסרה נקודת התחלה',['בחרו מאיזו מפה לצאת בתכנון המסלול.'])
 const goal=kind==='map'?mapName(target):kind==='switch'?switchName(target):itemName(target)
 const initial={map:start,flags:new Map(),path:[]}
 const queue=[initial],seen=new Set([stateKey(initial)])
 const stats={issues:new Set(),skipped:0,left:180000,tick(){if(--this.left<0)throw this}}
 const won=s=>kind==='map'?s.map===target:value(s,kind==='switch'?sw(target):it(target))>0
 let found=won(initial)?initial:null,cut=false
 try{
  for(let idx=0;idx<queue.length&&!found;idx++){
   const state=queue[idx],m=state.map
   if(state.path.length>=32){cut=true;continue}
   for(const {e,pi,page} of enabledPages(m,state,stats)){
    for(const out of execute(m,e,page,state,stats)){
      const key=stateKey(out)
      if(seen.has(key))continue
      if(seen.size>=2500)throw stats
      seen.add(key)
      const needs=pageNeeds(page.conditions)
      const step=sourceLabel(m,e,pi)+(page.trigger===3?' · אוטומטי':'')+(needs.length?'\n   תנאי עמוד · '+needs.join(' + '):'')+
          (out.notes.length?'\n   '+out.notes.join(' ← '):'')
      const next={map:out.map,flags:out.flags,path:state.path.concat(step)}
      if(won(next)){found=next;break}
      queue.push(next)
    }
    if(found)break
   }
  }
 }catch(err){if(err!==stats)throw err;cut=true}
 const lines=['התחלה · '+mapName(start)+'   /   יעד · '+goal]
 if(found)lines.push(...(found.path.length?found.path.map((x,i)=>(i+1)+'. '+x):['כבר נמצאים במפת היעד.']))
 else lines.push('לא מצאתי רצף נתמך. ייתכן שחסר קובץ, תנאי או אירוע שלא ניתן לפרש.')
 if(!found&&!hint){
   // These are source references, never inferred prerequisites for every path.
   const leads=[]
   for(const m of game.maps.values())for(const e of m.events)e.pages.forEach((p,i)=>{
     if(leads.length>=4)return
     const link=p.list.find(r=>{
       const [a,b,c]=r.parameters
       if(kind==='item')return r.code===126&&a===target&&b===0
       if(kind==='switch')return r.code===121&&a<=target&&b>=target&&c===0
       return r.code===201&&a===0&&b===target
     })
     if(!link)return
     const tests=pageNeeds(p.conditions)
     for(const r of p.list){
       if(r===link||tests.length>5)break
       if(r.code===111)tests.push(description(r))
     }
     if(p.trigger===3)tests.unshift('אירוע אוטומטי')
     if(p.list.some(r=>[355,356,357].includes(r.code)))tests.push('סקריפט או תוסף בעמוד')
     leads.push(sourceLabel(m.id,e,i)+(tests.length?' · בדיקות בעמוד · '+tests.join(' / '):''))
   })
   if(game.automatic)lines.push('אפשר לכתוב ״עלילה״ כדי לבדוק מה קורה באירועי פתיחה.')
   if(leads.length)lines.push('מקומות לבדיקה בקבצים, גם אם אינם נגישים כרגע',...leads)
   lines.push(...[...stats.issues].slice(0,5))
 }
 const warning=stats.skipped||game.automatic?'הניתוח חלקי. תזמון, אירועים מקבילים ופקודות לא נתמכות עשויים להשפיע על המסלול.':''
 if(warning)lines.push(warning)
 if(cut)lines.push('החיפוש הגיע למגבלת המורכבות. אפשר לבחור מפת התחלה קרובה יותר.')
 lines.push('נבדקו '+seen.size+' מצבים לפי נתוני משחק חדש.')
 if(found?.path.length){
   guide={goal,steps:found.path,full:lines,index:0,warning}
   if(hint)return follow('first')
 }
 result(found?'מסלול מוצע · '+goal:'המסלול לא הוכרע',lines)
}
function search(text,only=0){
 const words=norm(text).split(' ').filter(Boolean)
 const hits=[]
 let count=0
 function scan(source,commands,needs){
   const lines=commands.map(description).filter(Boolean)
   const label=source+(needs.length?' · דרוש '+needs.join(' + '):'')
   const hay=norm(label)+' '+lines.map(norm).join(' ')
   if(!words.every(w=>hay.includes(w)))return
   count++
   if(hits.length>=24)return
   const relevant=lines.filter(l=>words.some(w=>norm(l).includes(w)))
   const show=relevant.length?relevant:lines
   hits.push(label+'\n'+(show.slice(0,5).join(' · ')||'אין טקסט או פעולה מזוהים בעמוד הזה.'))
 }
 for(const m of game.maps.values()){
   if(only&&m.id!==only)continue
   for(const ev of m.events)ev.pages.forEach((p,i)=>scan(sourceLabel(m.id,ev,i),p.list,pageNeeds(p.conditions)))
 }
 if(!only)for(const c of game.common)if(c)scan('CommonEvents · '+clean(c.name)+' #'+c.id,c.list,[])
 if(!hits.length)hits.push('אין התאמה בטקסט הקריא. נסו מילה אחת, שם של אירוע או שם של חפץ.')
 if(count>hits.length)hits.push('מוצגות 24 מתוך '+count+' תוצאות. חיפוש מדויק יותר יצמצם את הרשימה.')
 result(only?'אירועים · '+mapName(only):'חיפוש באירועים · '+count,hits)
}
function mention(q,name,prefixes=['','ל','ב','מ','ה','אל','מה','לה','בה']){
 const n=norm(name)
 if(!n)return false
 const forms=[n]
 if(/^ה[א-ת]{3}/.test(n))forms.push(n.slice(1))
 return forms.some(t=>prefixes.some(p=>(' '+q+' ').includes(' '+p+t+' ')))
}
function ask(raw){
 const q=norm(raw)
 if(!q)return
 if(/^(מה הצעד הבא|מה עכשיו|ומה עכשיו|עוד רמז|רמז הבא|הבא|next|next hint|continue)$/.test(q))return follow('next')
 if(/^(למה|מדוע|פרטים|תסביר|why|explain)$/.test(q))return follow('why')
 if(/^(מסלול מלא|כל המסלול|full route|show route)$/.test(q))return follow('full')
 if(/^(עלילה|סדר אירועים|פתיחה|story|intro|flow)$/.test(q))return flow()
 if(/^(חפש|חיפוש|find|search) /.test(q))return search(q.replace(/^\S+ /,''))
 if(/^(מפות|maps|רשימת מפות)$/.test(q))return result('המפות במשחק',[...game.maps.values()].slice(0,200).map(m=>code(m.id)+' · '+m.name+' · '+m.events.length+' אירועים'))
 const hint=/(^| )(רמז|hint|בלי ספוילרים)( |$)/.test(q)
 const items=game.items.filter(x=>x&&valid(x.id)&&mention(q,x.name))
 const match=(m,p)=>[m.name,m.alias,code(m.id)].some(n=>mention(q,n,p))
 let maps=[...game.maps.values()].filter(m=>match(m))
 if(/מתג|להפעיל|מפעיל|activate|switch/.test(q)){
   const ids=[]
   array(game.sys.switches).forEach((n,i)=>{if(valid(i)&&mention(q,n))ids.push(i)})
   if(ids.length===1)return solve('switch',ids[0],hint)
   if(ids.length>1)return result('לאיזה מתג הכוונה?',ids.slice(0,15).map(i=>switchName(i)+' #'+i))
 }
 if(items.length&&(!maps.length||/משיג|מקבל|להשיג|get|obtain/.test(q))){
   if(items.length>1)return result('לאיזה חפץ הכוונה?',items.slice(0,15).map(x=>clean(x.name)+' #'+x.id))
   return solve('item',items[0].id,hint)
 }
 const from=maps.filter(m=>match(m,['מ','מה','from ','מ ','מה ']))
 const to=maps.filter(m=>match(m,['ל','לה','to ','אל ','ל ']))
 if(from.length&&to.length&&from.length===1&&to.length===1&&from[0]!==to[0]){
   $('start').value=String(from[0].id)
   maps=to
 }
 if(maps.length>1)return result('יש כמה מפות מתאימות',maps.slice(0,15).map(m=>mapName(m.id)+' · '+code(m.id)).concat('בחרו את המפה הרצויה בתכנון המסלול.'))
 if(maps.length===1){
   const m=maps[0]
   if(/אירוע|מה יש|events|inspect/.test(q))return search('',m.id)
   $('goal').value=String(m.id)
   return solve('map',m.id,hint)
 }
 search(q.replace(/^(?:(?:איפה|מה|מי|למה|מתי|איך|יש|היכן|נמצא|נמצאת|אפשר|למצוא|צריך|כדי|לפתוח|את|where|is|the|can|i|find) +)+/,''))
}
function openGame(data){
 const parsed=indexGame(data)
 guide=null;game=parsed
 $('intro').hidden=true;$('workspace').hidden=false
 $('title').textContent=clean(game.sys.gameTitle)||'מדריך המשחק'
 $('summary').textContent=[game.engine,game.maps.size+' מפות',game.events+' אירועים',(game.items.filter(Boolean).length===1?'חפץ אחד':game.items.filter(Boolean).length+' חפצים')].join(' · ')
 $('start').replaceChildren();$('goal').replaceChildren()
 if(!game.start)$('start').add(new Option('בחירת מפה',''))
 for(const m of game.maps.values())for(const k of ['start','goal'])$(k).add(new Option(m.name+' · '+code(m.id),String(m.id)))
 $('start').value=String(game.start||'')
 const next=[...game.maps.values()].filter(m=>m.id!==game.start).at(-1)||[...game.maps.values()][0]
 $('goal').value=String(next.id)
 $('settings').open=!game.start
 $('query').value=''
 $('query').placeholder='איך מגיעים ל'+next.name+'?'
 report(game.start?'':'מפת הפתיחה אינה זמינה. בחרו מיקום או חפשו בטקסט.')
 const tips=['אפשר לשאול איך מגיעים ל'+next.name+', לכתוב ״מפות״ או לחפש משפט מתוך המשחק.']
 const example=game.items.find(x=>x&&clean(x.name))
 if(example)tips.push('למשל, איפה משיגים את '+clean(example.name)+'?')
 if(game.automatic)tips.push('כתבו ״עלילה״ כדי לראות את סדר הפקודות באירועים אוטומטיים במפת ההתחלה.')
 tips.push('לבקשת צעד ראשון בלבד, כתבו ״רמז״ ואת שם היעד.')
 result('מה אפשר לבדוק?',tips)
 if(pending){$('query').value=pending;pending='';$('ask').click();return true}
}
function run(fn){
 if(!game)return
 $('ask').disabled=true
 try{fn()}catch{result('הניתוח נעצר',['המבנה הזה אינו נתמך. אפשר לבחור מפה אחרת או לחפש טקסט.'])}
 finally{$('ask').disabled=false}
}
$('pick').onclick=()=>{if('webkitdirectory' in $('folder'))$('folder').click();else $('files').click()}
$('multi').onclick=()=>$('files').click()
for(const k of ['folder','files'])$(k).onchange=e=>{const f=Array.from(e.target.files);e.target.value='';if(f.length)readFiles(f)}
$('ask').onclick=()=>run(()=>ask($('query').value))
$('query').onkeydown=e=>{if(e.key==='Enter'&&!e.isComposing){e.preventDefault();$('ask').click()}}
let pending=''
if(parent!==window)addEventListener('message',e=>{
 if(e.source!==parent||typeof e.data?.hermesRPG!=='string')return
 pending=clean(e.data.hermesRPG,160)
 if(game&&pending){$('query').value=pending;pending='';$('ask').click()}
})
$('start').onchange=$('goal').onchange=()=>{guide=null}
$('plan').onclick=()=>run(()=>solve('map',+$('goal').value))
$('inspect').onclick=()=>run(()=>{if(+$('start').value)search('',+$('start').value);else report('בחרו מפה תחילה.',true)})
$('reset').onclick=()=>{
 ++loadId;game=null;guide=null;pending=''
 $('intro').hidden=false;$('workspace').hidden=true
 for(const k of ['title','summary','answer','heading','start','goal'])$(k).replaceChildren()
 $('query').value='';$('query').placeholder='לאן להגיע או מה למצוא?'
 report('הנתונים הוסרו. אפשר לבחור משחק אחר.')
 $('pick').focus()
}
$('save').onclick=()=>{
 const text=['Hermes · '+$('title').textContent,$('heading').textContent,$('answer').textContent,$('limits').textContent].join('\n\n')
 const url=URL.createObjectURL(new Blob(['\ufeff',text],{type:'text/plain;charset=utf-8'}))
 const a=document.createElement('a');a.href=url;a.download='Hermes-RPG.txt';a.click()
 setTimeout(()=>URL.revokeObjectURL(url),2000)
}
$('demo').onclick=()=>{
 ++loadId
 if(openGame(DEMO))return
 $('query').value='איך מגיעים למגדל?'
 ask($('query').value)
}
const DEMO={"system":{"gameTitle":"אור בעמק · דוגמה","startMapId":1,"partyMembers":[1],"switches":["","אישור"],"variables":["","מטבעות"],"advanced":{"screenWidth":816}},"mapinfos":[null,{"id":1,"name":"הכיכר"},{"id":2,"name":"המערה"},{"id":3,"name":"המגדל"}],"items":[null,{"id":1,"name":"מפתח הירח","description":"כסף"}],"commonevents":[null,{"id":1,"name":"אוצר","trigger":0,"list":[{"code":126,"indent":0,"parameters":[1,0,0,1]},{"code":122,"indent":0,"parameters":[1,1,1,0,2]},{"code":0,"indent":0,"parameters":[]}]}],"map001":{"events":[null,{"id":1,"name":"תיבה","x":4,"y":6,"pages":[{"conditions":{},"trigger":0,"list":[{"code":117,"indent":0,"parameters":[1]},{"code":123,"indent":0,"parameters":["A",0]},{"code":0,"indent":0,"parameters":[]}]},{"conditions":{"selfSwitchValid":true,"selfSwitchCh":"A"},"trigger":0,"list":[{"code":401,"indent":0,"parameters":["ריקה"]},{"code":0,"indent":0,"parameters":[]}]}]},{"id":2,"name":"שומר","x":4,"y":6,"pages":[{"conditions":{},"trigger":0,"list":[{"code":401,"indent":0,"parameters":["נדרש מפתח הירח"]},{"code":0,"indent":0,"parameters":[]}]},{"conditions":{"itemValid":true,"itemId":1},"trigger":0,"list":[{"code":102,"indent":0,"parameters":[["לברוח","להראות מפתח"],-1,0,2,0]},{"code":402,"indent":0,"parameters":[0,"לברוח"]},{"code":401,"indent":1,"parameters":["ברחת"]},{"code":0,"indent":1,"parameters":[]},{"code":402,"indent":0,"parameters":[1,"להראות מפתח"]},{"code":121,"indent":1,"parameters":[1,1,0]},{"code":201,"indent":1,"parameters":[0,2,2,3,2,0]},{"code":0,"indent":1,"parameters":[]},{"code":404,"indent":0,"parameters":[]},{"code":0,"indent":0,"parameters":[]}]}]}],"width":12,"height":12,"displayName":"הכיכר"},"map002":{"events":[null,{"id":1,"name":"מעלית","x":4,"y":6,"pages":[{"conditions":{"switch1Valid":true,"switch1Id":1},"trigger":0,"list":[{"code":111,"indent":0,"parameters":[1,1,0,2,1]},{"code":201,"indent":1,"parameters":[0,3,2,3,2,0]},{"code":0,"indent":1,"parameters":[]},{"code":411,"indent":0,"parameters":[]},{"code":401,"indent":1,"parameters":["צריך שני מטבעות"]},{"code":0,"indent":1,"parameters":[]},{"code":412,"indent":0,"parameters":[]},{"code":0,"indent":0,"parameters":[]}]}]}],"width":12,"height":12,"displayName":"המערה"},"map003":{"events":[null],"width":12,"height":12,"displayName":"המגדל"}}
</script>
</body></html>
"""
