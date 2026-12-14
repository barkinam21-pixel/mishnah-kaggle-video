"""Private Codespaces chat for the existing Hermes Go profile."""
import json, os, pathlib, sqlite3, subprocess, sys, time, uuid, threading, concurrent.futures
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
D=pathlib.Path.home()/'.agent-cloud-pilot-v11'
P=D/'hermes-go-profile'
S=D/'hermes-v27/install-home/.hermes/hermes-agent'
W=P/'pilot-work'
DB=P/'pilot-chat.sqlite'
model='deepseek-v4.1-flash'
def db():
    return sqlite3.connect(DB,timeout=15)
def private():
    rows=json.loads(subprocess.check_output(['gh','codespace','ports','-c',os.environ['CODESPACE_NAME'],'--json','sourcePort,visibility'],timeout=12))
    if [r['visibility'] for r in rows if r['sourcePort']==8765]!=['private']: raise RuntimeError('Private port required')
def agent():
    sys.path.insert(0,str(S))
    from run_agent import AIAgent
    req=json.load(sys.stdin)
    a=AIAgent(model=model,provider='opencode-go',base_url='https://opencode.ai/zen/go/v1',api_key=os.environ['OPENCODE_GO_API_KEY'],max_iterations=12,enabled_toolsets=['memory','file','terminal','todo'],quiet_mode=True)
    result=a.run_conversation(req['prompt'],conversation_history=req['history'])
    if result.get('failed') or not result.get('final_response'): raise RuntimeError('No reply')
    print('PILOT_RESULT='+json.dumps(result['final_response']),flush=True)
def work(i):
    with db() as c:
        chat,prompt=c.execute('select chat,prompt from jobs where id=?',(i,)).fetchone()
        hist=c.execute("select prompt,reply from jobs where chat=? and state='done' and id<? order by id desc limit 8",(chat,i)).fetchall()
        c.execute("update jobs set state='running' where id=?",(i,))
    try:
        private()
        history=[dict(role=r,content=v[:4000]) for pair in reversed(hist) for r,v in zip(('user','assistant'),pair)]
        env={k:os.environ[k] for k in ('PATH','HOME','OPENCODE_GO_API_KEY')}
        env.update(HERMES_HOME=str(P),LANG='C.UTF-8',PYTHONNOUSERSITE='1',UV_OFFLINE='1',PIP_NO_INDEX='1')
        out=subprocess.run([str(py),str(pathlib.Path(__file__).resolve()),'worker'],input=json.dumps(dict(prompt=prompt,history=history)),text=True,capture_output=True,cwd=W,env=env,timeout=600)
        lines=[l[13:] for l in out.stdout.splitlines() if l.startswith('PILOT_RESULT=')]
        if not lines:
            import re
            print('worker failure',out.returncode,re.findall(r'\b\w*(?:Error|Exception)\b|\b(?:401|403|429|502)\b',out.stderr+out.stdout)[-6:],flush=True)
            raise RuntimeError()
        reply=json.loads(lines[-1]).replace(env['OPENCODE_GO_API_KEY'],'[redacted]')
        state='done'
    except Exception as e:
        state,reply='paused','המשימה נעצרה. בדוק מה כבר בוצע לפני ניסיון נוסף. '+type(e).__name__
    with db() as c:c.execute('update jobs set state=?,reply=? where id=?',(state,reply,i))
HTML="""<!doctype html><html dir=rtl lang=he><meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1"><title>Hermes · שיחות</title>
<style>body{background:#101b25;color:#eef6ff;font:18px/1.6 system-ui;margin:auto;max-width:820px;padding:16px}header,form{display:flex;gap:10px;align-items:center;background:#101b25;position:sticky;padding:12px 0}header{top:0}form{bottom:0}button,textarea,select{border:0;border-radius:12px;padding:12px;font:inherit;background:#233749;color:inherit;max-width:45%}button{background:#86e4cf;color:#102132;cursor:pointer}textarea{flex:1;max-width:100%;min-width:0}article{white-space:pre-wrap;overflow-wrap:anywhere;padding:14px;border-radius:14px;background:#1a2a38;margin:10px 0}main{min-height:60vh}small{color:#86e4cf}</style>
<header><b>Hermes</b><select aria-label="שיחות"></select><button id=newchat>שיחה חדשה</button></header><small>OpenCode Go · DeepSeek V4.1 Flash</small><main></main><form><textarea required maxlength=12000 placeholder="מה תרצה שאעשה?" aria-label="הודעה"></textarea><button>שלח</button></form>
<script>
const el=s=>document.querySelector(s),sel=el('select'),box=el('textarea'),main=el('main');let token='',chat=localStorage.chat||'',last='';
function choose(v){chat=localStorage.chat=v;last='';refresh()}
sel.onchange=()=>choose(sel.value);el('#newchat').onclick=()=>choose(crypto.randomUUID());
async function refresh(){try{let r=await fetch('/jobs');if(!r.ok)throw Error();token=r.headers.get('X-Pilot-CSRF');let rows=await r.json();if(!chat)chat=localStorage.chat=rows.at(-1)?.[0]||crypto.randomUUID();let key=JSON.stringify(rows)+chat;if(key===last)return;last=key;let names=new Map();for(let [id,p] of rows)if(!names.has(id))names.set(id,p.slice(0,28));if(!names.has(chat))names.set(chat,'שיחה חדשה');sel.replaceChildren(...Array.from(names,([id,n])=>new Option(n,id,false,id===chat)));main.replaceChildren();for(let [id,p,a,s] of rows)if(id===chat){let t=document.createElement('article');t.dir='auto';t.textContent=p+'\\n\\n'+(a||({running:'עובד…',queued:'בתור…',paused:'הופסקה בעת כיבוי'}[s]));main.append(t)}if(!main.children.length)main.textContent='אפשר להתחיל במשימה קטנה, למשל יצירת קובץ ובדיקת התוכן שלו.'}catch{last='';main.textContent='אין חיבור לשרת. ההודעות השמורות ייטענו בחידוש החיבור.'}}
el('form').onsubmit=async e=>{e.preventDefault();let p=box.value;if(!p.trim())return;let b=el('form button');b.disabled=true;try{let r=await fetch('/jobs',{method:'POST',headers:{'X-Pilot-CSRF':token,'Content-Type':'application/json'},body:JSON.stringify([chat,p])});if(!r.ok)throw Error();box.value='';await refresh();window.scrollTo(0,document.body.scrollHeight)}catch{alert('השליחה לא אושרה. בדוק את השיחה לפני שליחה חוזרת.')}finally{b.disabled=false}};refresh();setInterval(refresh,5000)
</script></html>"""
import secrets
csrf=secrets.token_urlsafe(32)
class Handler(BaseHTTPRequestHandler):
    def log_message(self,*args):pass
    def check(self):
        if self.headers.get('Host') not in (host,'127.0.0.1:8765','localhost:8765'):return False
        return self.headers.get('Sec-Fetch-Site','none') in ('same-origin','none')
    def send(self,data,mime='application/json'):
        self.send_response(200)
        self.send_header('Content-Type',mime+'; charset=utf-8')
        self.send_header('X-Pilot-CSRF',csrf)
        self.send_header('Cache-Control','no-store')
        self.send_header('X-Frame-Options','DENY')
        self.send_header('Content-Length',str(len(data)))
        self.end_headers();self.wfile.write(data)
    def do_GET(self):
        if self.path!='/' and not self.check():return self.send_error(403)
        if self.path=='/':return self.send(HTML.encode(),'text/html')
        if self.path!='/jobs':return self.send_error(404)
        with db() as c:rows=c.execute('select chat,prompt,reply,state from jobs order by id desc limit 150').fetchall()
        self.send(json.dumps(rows[::-1]).encode())
    def do_POST(self):
        if not self.check() or self.path!='/jobs' or not secrets.compare_digest(self.headers.get('X-Pilot-CSRF',''),csrf) or self.headers.get('Sec-Fetch-Site')!='same-origin' or self.headers.get('Content-Type')!='application/json':return self.send_error(403)
        try:
            n=int(self.headers['Content-Length'])
            if not 0<n<=50000:raise ValueError()
            chat,p=json.loads(self.rfile.read(n))
            if str(uuid.UUID(chat))!=chat or not isinstance(p,str) or not 0<len(p.strip())<=12000:raise ValueError()
        except Exception:return self.send_error(400)
        with db() as c:c.execute("insert into jobs(chat,prompt,state) values(?,?,'queued')",(chat,p))
        self.send(b'true')
def guard():
    while True:
        time.sleep(45)
        try:private()
        except Exception:
            server.shutdown()
            return
def dispatch():
    pool=concurrent.futures.ThreadPoolExecutor(2)
    busy={}
    while True:
        busy={k:v for k,v in busy.items() if not v.done()}
        with db() as c:rows=c.execute("select chat,min(id) from jobs where state='queued' group by chat order by min(id)").fetchall()
        for k,i in rows:
            if len(busy)<2 and k not in busy:busy[k]=pool.submit(work,i)
        time.sleep(1)
if __name__=='__main__':
    os.umask(0o077)
    if sys.argv[1:]==['worker']:agent();sys.exit()
    private()
    if not os.environ.get('OPENCODE_GO_API_KEY'):raise RuntimeError('Go key missing')
    host=os.environ['CODESPACE_NAME']+'-8765.'+os.environ['GITHUB_CODESPACES_PORT_FORWARDING_DOMAIN']
    py=next(P.glob('installs/*/environments/*/venv/bin/python'))
    W.mkdir(exist_ok=True)
    server=ThreadingHTTPServer(('127.0.0.1',8765),Handler)
    with db() as c:
        c.execute('create table if not exists jobs(id integer primary key,chat text,prompt text,reply text,state text)')
        c.execute("update jobs set state='paused' where state='running'")
    threading.Thread(target=dispatch,daemon=True).start()
    threading.Thread(target=guard,daemon=True).start()
    print('https://'+host,flush=True)
    server.serve_forever()
