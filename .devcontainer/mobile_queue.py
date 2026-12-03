"""V27 phone-sized queue. HTTP process does not import or invoke Hermes."""
import fcntl, html, http.server, json, os, pathlib, secrets, threading, time, urllib.parse, uuid
import coding_tasks, dashboard, file_tasks, flexible, live_flexible

NAMES=("input.txt","note.txt")
MAX_PENDING=5

class Server(http.server.ThreadingHTTPServer):
    daemon_threads=True
    def __init__(self,address,root,allowed_hosts):
        if address[0]!="127.0.0.1" or not allowed_hosts:
            raise ValueError("Loopback binding and explicit host allowlist required")
        self.root=pathlib.Path(root)
        self.root.mkdir(mode=0o700,parents=True,exist_ok=True)
        self.allowed_hosts=set(allowed_hosts)
        self.csrf=secrets.token_urlsafe(32)
        self.nonce=secrets.token_urlsafe(24)
        self.submit_lock=threading.Lock()
        super().__init__(address,Handler)
        db=live_flexible.open_queue(self.root)
        db.close()

STYLE="body{font:18px system-ui;max-width:640px;margin:auto;padding:18px;background:#161b22;color:#e6edf3}textarea,button{display:block;width:100%;box-sizing:border-box;padding:12px;font:inherit;margin:8px 0 16px}a{color:#9fc7ff}article{border:1px solid #667;border-radius:10px;padding:12px;margin:12px 0}pre{white-space:pre-wrap;overflow-wrap:anywhere}label{display:block}"
def page(body,refresh=False):
    return '<!doctype html><html lang="he" dir="rtl"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'+('<meta http-equiv="refresh" content="5">' if refresh else '')+'<title>Hermes Pilot</title><style>'+STYLE+'</style></head><body>'+body+'</body></html>'

class Handler(dashboard.Handler):
    def do_GET(self):
        if not self.host_ok():return self.reply(403)
        if self.path=="/":
            csrf=html.escape(self.server.csrf);nonce=html.escape(self.server.nonce)
            return self.reply(200,page(f'''<h1>Hermes — משימות</h1><p>ניסוי קבצים מלאכותיים בלבד. אין להזין מידע אישי. אפשר לסגור את הדף לאחר השליחה.</p><form method="post" action="/"><input type="hidden" name="csrf" value="{csrf}"><input type="hidden" name="nonce" value="{nonce}"><label>הוראות<textarea name="goal" maxlength="500" required>Trim and lowercase input.txt. Uppercase note.txt.</textarea></label><label>input.txt<textarea name="input" maxlength="1000" required>  HELLO World  </textarea></label><label>note.txt<textarea name="note" maxlength="1000" required>mixed Case</textarea></label><label><input type="checkbox" name="synthetic" value="yes" required> תוכן מלאכותי בלבד</label><button>שלח משימה</button></form><a href="/status">התקדמות ותוצאות</a>'''))
        if self.path!="/status":return self.reply(404)
        db=live_flexible.open_queue(self.server.root)
        try:
            rows=db.execute("SELECT id FROM flexible ORDER BY rowid DESC LIMIT 20").fetchall()
            tasks=[(row[0],flexible.status(db,row[0])) for row in rows]
        finally:db.close()
        parts=[]
        for tid,t in tasks:
            entry="<article><b>"+html.escape(t["phase"])+"</b><p>"+html.escape(t["spec"]["goal"])+"</p><small>"+tid+"</small>"
            if t["phase"]=="passed":
                dest=self.server.root/"file-runs"/tid
                names=t["history"][-1].get("files",NAMES) if t["history"] else NAMES
                for name in names:
                    try:coding_tasks.file_name(name)
                    except ValueError:continue
                    f=dest/name
                    if f.is_file() and not f.is_symlink():
                        entry+="<p>"+html.escape(name)+"</p><pre dir='auto'>"+html.escape(f.read_text()[:4096])+"</pre>"
            elif t["phase"]=="failed":
                failure=next((event for event in reversed(t["history"])
                              if isinstance(event,dict) and
                              (isinstance(event.get("detail"),str) or isinstance(event.get("error"),str))),{})
                reason=next((failure[key] for key in ("detail","error")
                             if isinstance(failure.get(key),str) and failure[key]),"סיבה לא זמינה")
                entry+="<p>המשימה נכשלה. לא פורסם תוצר.</p><pre>"+html.escape(reason[:500])+"</pre>"
            parts.append(entry+"</article>")
        return self.reply(200,page('<h1>התקדמות</h1><p>אם הסוכן אינו פעיל, המשימות נשארות בתור. אין לשלוח שוב משימה שכבר נשמרה.</p><a href="/">משימה חדשה</a>'+("".join(parts) or "<p>אין משימות</p>"),refresh=any(t["phase"] in ("queued","reserved","planned","repair") for _,t in tasks)))
    def do_POST(self):
        if not self.host_ok() or self.path!="/":return self.reply(403)
        try:
            n=int(self.headers.get("Content-Length","0"))
            if not 0<n<=20000 or self.headers.get_content_type()!="application/x-www-form-urlencoded":return self.reply(400)
            q=urllib.parse.parse_qs(self.rfile.read(n).decode(),strict_parsing=True,max_num_fields=6,keep_blank_values=True)
            if set(q)!={"csrf","nonce","goal","input","note","synthetic"} or any(len(v)!=1 for v in q.values()):return self.reply(400)
            if q["synthetic"]!=["yes"] or not secrets.compare_digest(q["csrf"][0].encode(),self.server.csrf.encode()):return self.reply(403)
            goal=q["goal"][0];files={NAMES[0]:q["input"][0],NAMES[1]:q["note"][0]}
            if not 1<=len(goal)<=500 or any(not 1<=len(v)<=1000 for v in files.values()):return self.reply(400)
            with self.server.submit_lock:
                if not secrets.compare_digest(q["nonce"][0].encode(),self.server.nonce.encode()):return self.reply(409)
                db=live_flexible.open_queue(self.server.root)
                try:
                    # Serialize admission with the optional workflow scheduler.
                    db.execute("BEGIN IMMEDIATE")
                    if db.execute("SELECT count(*) FROM flexible WHERE phase IN ('queued','reserved','planned','repair')").fetchone()[0]>=MAX_PENDING:return self.reply(409,"Queue full")
                    if db.execute("SELECT count(*) FROM flexible").fetchone()[0]>=100:return self.reply(409,"Session storage limit")
                    file_tasks.submit(db,goal,files)
                finally:db.close()
                self.server.nonce=secrets.token_urlsafe(24)
            self.send_response(303);self.send_header("Location","/status");self.send_header("Cache-Control","no-store");self.send_header("Content-Length","0");self.end_headers()
        except (ValueError,TypeError,UnicodeError):return self.reply(400)

def run_worker(root,planner_factory,limit=5,seconds=600,*,coding_executor=None):
    """Independent, serialized, time/task-bounded consumer. No HTTP server here."""
    root=pathlib.Path(root);root.mkdir(mode=0o700,parents=True,exist_ok=True)
    if not 1<=limit<=5 or not 1<=seconds<=900:raise ValueError("Worker budget")
    owner=uuid.uuid4().hex
    with (root/"worker.lock").open("a") as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        db=live_flexible.open_queue(root)
        try:
            file_tasks.recover(db,root,owner)
            done=[];deadline=time.monotonic()+seconds
            while len(done)<limit and time.monotonic()<deadline:
                row=db.execute("SELECT id FROM flexible WHERE phase='queued' ORDER BY rowid LIMIT 1").fetchone()
                if row is None:
                    time.sleep(.25);continue
                tid=row[0];spec=flexible.status(db,tid)["spec"]
                if spec.get("kind")!="files" or set(spec.get("files",{}))!=set(NAMES):raise RuntimeError("Unsupported queue task")
                def ask(phase,data):
                    if not hasattr(ask,"planner"):ask.planner=planner_factory()
                    return ask.planner.ask(phase,data)
                try:result=file_tasks.run(db,tid,ask,root,owner,coding_executor=coding_executor,
                                          deadline=deadline if coding_executor else None)
                except Exception as exc:
                    print("V29_WORKER_ERROR",type(exc).__name__,str(exc)[:500],flush=True)
                    raise
                done.append((tid,result["phase"]))
                print("V27_TASK_TERMINAL",tid,result["phase"],flush=True)
            return done
        finally:db.close()
