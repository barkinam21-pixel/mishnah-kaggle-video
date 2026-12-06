"""V27 phone-sized queue. HTTP process does not import or invoke Hermes."""
import base64, binascii, fcntl, html, http.server, json, os, pathlib, secrets, threading, time, urllib.parse, uuid
import acceptance, autonomous, coding_tasks, dashboard, file_tasks, flexible, live_flexible, workflow_state

NAMES=("input.txt","note.txt")
MAX_PENDING=5

class Server(http.server.ThreadingHTTPServer):
    daemon_threads=True
    def __init__(self,address,root,allowed_hosts,access_check=None,auth_token=None):
        if address[0]!="127.0.0.1" or not allowed_hosts:
            raise ValueError("Loopback binding and explicit host allowlist required")
        self.root=pathlib.Path(root)
        self.root.mkdir(mode=0o700,parents=True,exist_ok=True)
        self.allowed_hosts=set(allowed_hosts)
        self.access_check=access_check
        if auth_token is not None and (not isinstance(auth_token,str) or len(auth_token)<32 or not auth_token.isascii()):
            raise ValueError("Strong dashboard password required")
        self.auth_token=auth_token
        self.csrf=secrets.token_urlsafe(32)
        self.nonce=secrets.token_urlsafe(24)
        self.submit_lock=threading.Lock()
        super().__init__(address,Handler)
        db=live_flexible.open_queue(self.root)
        try:autonomous.initialize(db)
        finally:db.close()

STYLE="body{font:18px system-ui;max-width:640px;margin:auto;padding:18px;background:#161b22;color:#e6edf3}textarea,button{display:block;width:100%;box-sizing:border-box;padding:12px;font:inherit;margin:8px 0 16px}a{color:#9fc7ff}article{border:1px solid #667;border-radius:10px;padding:12px;margin:12px 0}pre{white-space:pre-wrap;overflow-wrap:anywhere}label{display:block}"
def page(body,refresh=False):
    return '<!doctype html><html lang="he" dir="rtl"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'+('<meta http-equiv="refresh" content="5">' if refresh else '')+'<title>Hermes Pilot</title><style>'+STYLE+'</style></head><body>'+body+'</body></html>'

class Handler(dashboard.Handler):
    def authorize(self):
        if not self.host_ok():
            self.reply(403)
            return False
        if self.server.auth_token is not None:
            header=self.headers.get("Authorization","")
            try:
                scheme,encoded=header.split(" ",1)
                decoded=base64.b64decode(encoded,validate=True)
                user,password=decoded.split(b":",1)
                valid=scheme.lower()=="basic" and user==b"pilot" and secrets.compare_digest(password,self.server.auth_token.encode())
            except (ValueError,binascii.Error):
                valid=False
            if not valid:
                self.send_response(401)
                self.send_header("WWW-Authenticate",'Basic realm="Agent Cloud Pilot", charset="UTF-8"')
                self.send_header("Cache-Control","no-store")
                self.send_header("Content-Length","0")
                self.end_headers()
                return False
        if self.server.access_check is not None:
            try:self.server.access_check()
            except (RuntimeError,OSError):
                self.reply(403)
                return False
        return True

    def do_GET(self):
        if not self.authorize():return
        path = self.path.partition("?")[0]
        if path=="/":
            csrf=html.escape(self.server.csrf);nonce=html.escape(self.server.nonce)
            return self.reply(200,page(f'''<h1>Hermes — משימות</h1><p>ניסוי קבצים מלאכותיים בלבד. אין להזין מידע אישי. אפשר לסגור את הדף לאחר השליחה.</p><form method="post" action="/"><input type="hidden" name="csrf" value="{csrf}"><input type="hidden" name="nonce" value="{nonce}"><label>הוראות<textarea name="goal" maxlength="500" required>Trim and lowercase input.txt. Uppercase note.txt.</textarea></label><label>input.txt<textarea name="input" maxlength="1000" required>  HELLO World  </textarea></label><label>note.txt<textarea name="note" maxlength="1000" required>mixed Case</textarea></label><label><input type="checkbox" name="synthetic" value="yes" required> תוכן מלאכותי בלבד</label><button>שלח משימה</button></form><a href="/workflow">משימה רב־שלבית</a><a href="/memory">זיכרון מקומי</a><a href="/status">התקדמות ותוצאות</a>'''))
        if path=="/workflow":
            csrf=html.escape(self.server.csrf);nonce=html.escape(self.server.nonce)
            return self.reply(200,page(f'''<h1>משימה רב־שלבית</h1><p>הסוכן יתכנן עד ארבעה שלבים. אין להזין מידע אישי. מספקים דוגמאות קבלה עצמאיות ל-main.py.</p><form method="post" action="/workflow"><input type="hidden" name="csrf" value="{csrf}"><input type="hidden" name="nonce" value="{nonce}"><label>מטרה<textarea name="goal" maxlength="500" required></textarea></label><label>input.txt<textarea name="input" maxlength="1000" required></textarea></label><label>note.txt<textarea name="note" maxlength="1000" required></textarea></label><label>בדיקות קבלה JSON (1–3)<textarea dir="ltr" name="cases" maxlength="6000" required placeholder='[{{"input":"abc","note":"?","expected_input":"ABC","expected_note":"?"}}]'></textarea></label><label>תחום זיכרון לשימוש מפורש (אופציונלי)<input name="scope" maxlength="32"></label><label><input type="checkbox" name="synthetic" value="yes" required> תוכן מלאכותי בלבד</label><button>שלח ותכנן</button></form><a href="/status">התקדמות ותוצאות</a>'''))
        if path=="/memory":
            csrf=html.escape(self.server.csrf);nonce=html.escape(self.server.nonce)
            db=live_flexible.open_queue(self.server.root)
            try:notes=db.execute("SELECT scope,key,value,revision FROM v30_memory ORDER BY scope,key LIMIT 100").fetchall()
            finally:db.close()
            entries="".join("<article><b>"+html.escape(scope+"/"+key)+"</b> (rev "+str(rev)+")<pre>"+html.escape(value)+"</pre></article>" for scope,key,value,rev in notes)
            return self.reply(200,page(f'''<h1>זיכרון מקומי</h1><p>פתקים מלאכותיים בלבד. לכל עדכון או מחיקה יש לציין את מספר הגרסה הנוכחי. פתקים נשלפים רק במשימה שבוחרת תחום.</p><form method="post" action="/memory"><input type="hidden" name="csrf" value="{csrf}"><input type="hidden" name="nonce" value="{nonce}"><label>תחום<input name="scope" maxlength="32" required></label><label>מפתח<input name="key" maxlength="32" required></label><label>תוכן<textarea name="value" maxlength="1000"></textarea></label><label>גרסה קיימת (ריק ליצירה)<input name="revision" inputmode="numeric"></label><label><input type="checkbox" name="synthetic" value="yes" required> תוכן מלאכותי בלבד</label><button name="action" value="save">שמור</button><button name="action" value="delete">מחק</button></form>{entries}<a href="/">משימות</a>'''))
        if path!="/status":return self.reply(404)
        db=live_flexible.open_queue(self.server.root)
        try:
            rows=db.execute("""SELECT f.id FROM flexible f WHERE NOT EXISTS
                (SELECT 1 FROM autonomous_steps s WHERE s.task=f.id) AND NOT EXISTS
                (SELECT 1 FROM autonomous_attempts a WHERE a.task=f.id)
                ORDER BY f.rowid DESC LIMIT 20""").fetchall()
            tasks=[(row[0],flexible.status(db,row[0])) for row in rows]
            jobs=[autonomous.status(db,row[0]) for row in db.execute("SELECT id FROM autonomous_jobs ORDER BY created DESC LIMIT 20")]
            failures={}
            for job in jobs:
                for step in job["steps"]:
                    if step["task"]:
                        child=db.execute("SELECT phase,history FROM flexible WHERE id=?",(step["task"],)).fetchone()
                        if child and child[0]=="failed":
                            events=json.loads(child[1])
                            failures[step["task"]]=next((event.get("detail") or event.get("error")
                                for event in reversed(events) if isinstance(event,dict) and
                                (isinstance(event.get("detail"),str) or isinstance(event.get("error"),str))),"")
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
        workflows=[]
        for job in jobs:
            entry="<article><b>workflow: "+html.escape(job["phase"])+"</b><p>"+html.escape(job["goal"])+"</p><small>"+job["id"]+"</small>"
            if job["error"]:entry+="<pre>"+html.escape(job["error"])+"</pre>"
            if job["phase"]=="failed":
                entry+='<form method="post" action="/resume"><input type="hidden" name="csrf" value="'+html.escape(self.server.csrf)+'"><input type="hidden" name="nonce" value="'+html.escape(self.server.nonce)+'"><input type="hidden" name="job" value="'+job["id"]+'"><button>נסה להמשיך פעם אחת</button></form>'
            for step in job["steps"]:
                entry+="<p>"+str(step["position"]+1)+". "+html.escape(step["goal"])+" — "+html.escape(step["phase"])+"</p>"
                if step["task"] in failures:entry+="<pre>"+html.escape(str(failures[step["task"]])[:500])+"</pre>"
            for attempt in job["attempts"]:
                entry+="<p>ניסיון קודם: "+html.escape(attempt["task"])+" — "+html.escape(attempt["error"])+"</p>"
            if job["phase"]=="complete" and job["steps"]:
                try:
                    db=live_flexible.open_queue(self.server.root)
                    try:outputs=autonomous.completed_outputs(db,self.server.root,job["id"])
                    finally:db.close()
                    for name in sorted(outputs):
                        entry+="<p>"+html.escape(name)+"</p><pre dir='auto'>"+html.escape(outputs[name][:4096])+"</pre>"
                    if job["acceptance"] is None:entry+="<p>התוצאות נבדקו בידי המודל בלבד; נדרש אימות עצמאי.</p>"
                    else:entry+="<p>עבר בדיקות קבלה שסיפק המשתמש; בדיקות מדגמיות אינן מבטיחות נכונות מלאה.</p>"
                except (ValueError,KeyError,TypeError,OSError):
                    entry+="<p>שגיאת שלמות בתוצרים; יש לבדוק את המשימה.</p>"
            workflows.append(entry+"</article>")
        return self.reply(200,page('<h1>התקדמות</h1><p>אם הסוכן אינו פעיל, המשימות נשארות בתור. אין לשלוח שוב משימה שכבר נשמרה.</p><a href="/">משימה חדשה</a>'+("".join(workflows+parts) or "<p>אין משימות</p>"),refresh=any(t["phase"] in ("queued","reserved","planned","repair") for _,t in tasks) or any(j["phase"] in ("queued","planning","running") for j in jobs)))
    def do_POST(self):
        if not self.authorize():return
        if self.path not in ("/","/workflow","/memory","/resume"):return self.reply(403)
        if self.path in ("/workflow","/memory","/resume"):return self.special_post()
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

    def special_post(self):
        try:
            n=int(self.headers.get("Content-Length","0"))
            if not 0<n<=20000 or self.headers.get_content_type()!="application/x-www-form-urlencoded":return self.reply(400)
            q=urllib.parse.parse_qs(self.rfile.read(n).decode(),strict_parsing=True,max_num_fields=8,keep_blank_values=True)
            keys=({"csrf","nonce","goal","input","note","scope","synthetic","cases"} if self.path=="/workflow"
                  else ({"csrf","nonce","scope","key","value","revision","synthetic","action"} if self.path=="/memory"
                        else {"csrf","nonce","job"}))
            if set(q)!=keys or any(len(v)!=1 for v in q.values()):return self.reply(400)
            if (self.path!="/resume" and q["synthetic"]!=["yes"]) or not secrets.compare_digest(q["csrf"][0].encode(),self.server.csrf.encode()):return self.reply(403)
            with self.server.submit_lock:
                if not secrets.compare_digest(q["nonce"][0].encode(),self.server.nonce.encode()):return self.reply(409)
                db=live_flexible.open_queue(self.server.root)
                try:
                    if self.path=="/workflow":
                        autonomous.submit(db,q["goal"][0],{"input.txt":q["input"][0],"note.txt":q["note"][0]},q["scope"][0],synthetic_confirmed=True,cases=json.loads(q["cases"][0]))
                    elif self.path=="/resume":
                        autonomous.resume(db,self.server.root,q["job"][0])
                    else:
                        revision=int(q["revision"][0]) if q["revision"][0] else None
                        if q["action"]==["save"]:
                            workflow_state.remember(db,q["scope"][0],q["key"][0],q["value"][0],user_confirmed=True,expected_revision=revision)
                        elif q["action"]==["delete"] and revision is not None:
                            if not workflow_state.forget(db,q["scope"][0],q["key"][0],expected_revision=revision):return self.reply(409,"Memory revision conflict")
                        else:return self.reply(400)
                finally:db.close()
                self.server.nonce=secrets.token_urlsafe(24)
            self.send_response(303);self.send_header("Location","/memory" if self.path=="/memory" else "/status");self.send_header("Cache-Control","no-store");self.send_header("Content-Length","0");self.end_headers()
        except (ValueError,TypeError,UnicodeError):return self.reply(400)

def run_worker(root,planner_factory,limit=5,seconds=600,*,coding_executor=None,stop_when_idle=False):
    """Independent, serialized, time/task-bounded consumer. No HTTP server here."""
    root=pathlib.Path(root);root.mkdir(mode=0o700,parents=True,exist_ok=True)
    if not 1<=limit<=5 or not 1<=seconds<=900:raise ValueError("Worker budget")
    owner=uuid.uuid4().hex
    with (root/"worker.lock").open("a") as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        db=live_flexible.open_queue(root)
        try:
            autonomous.initialize(db)
            file_tasks.recover(db,root,owner)
            autonomous.recover(db)
            done=[];deadline=time.monotonic()+seconds
            while len(done)<limit and time.monotonic()<deadline:
                if coding_executor is not None:
                    autonomous.plan_one(db,planner_factory)
                    if time.monotonic()>=deadline:break
                    for (job,) in db.execute("SELECT id FROM autonomous_jobs WHERE phase='running' ORDER BY created,id").fetchall():
                        autonomous.advance(db,root,job)
                if time.monotonic()>=deadline:break
                row=db.execute("""SELECT f.id FROM flexible f
                    LEFT JOIN autonomous_steps s ON s.task=f.id
                    LEFT JOIN autonomous_jobs j ON j.id=s.job
                    WHERE f.phase='queued' AND (s.task IS NULL OR (? AND s.phase='submitted' AND j.phase='running'))
                    ORDER BY f.rowid LIMIT 1""",(coding_executor is not None,)).fetchone()
                if row is None:
                    if stop_when_idle:break
                    time.sleep(.25);continue
                tid=row[0];spec=flexible.status(db,tid)["spec"]
                is_workflow=db.execute("SELECT 1 FROM autonomous_steps WHERE task=?",(tid,)).fetchone() is not None
                files=spec.get("files")
                if spec.get("kind")!="files" or not isinstance(files,dict) or not set(NAMES)<=set(files) or (not is_workflow and set(files)!=set(NAMES)):
                    raise RuntimeError("Unsupported queue task")
                coding_tasks.check_files(files)
                if sum(len(value.encode()) for value in files.values())>coding_tasks.WASI_FILE_BUDGET:raise RuntimeError("Workspace aggregate bound")
                def ask(phase,data):
                    if not hasattr(ask,"planner"):ask.planner=planner_factory()
                    return ask.planner.ask(phase,data)
                checks=spec.get("acceptance")
                if checks is not None and coding_executor is None:raise RuntimeError("Independent acceptance requires workflow coding executor")
                check=(lambda outputs:acceptance.check(checks,outputs,coding_executor,deadline)) if checks is not None else None
                try:result=file_tasks.run(db,tid,ask,root,owner,coding_executor=coding_executor,
                                          deadline=deadline if coding_executor else None,acceptance_check=check)
                except Exception as exc:
                    print("V29_WORKER_ERROR",type(exc).__name__,str(exc)[:500],flush=True)
                    raise
                done.append((tid,result["phase"]))
                print("V27_TASK_TERMINAL",tid,result["phase"],flush=True)
                if coding_executor is not None:
                    for (job,) in db.execute("SELECT id FROM autonomous_jobs WHERE phase='running' ORDER BY created,id").fetchall():
                        autonomous.advance(db,root,job)
            return done
        finally:db.close()
