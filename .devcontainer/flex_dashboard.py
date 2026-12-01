"""Private mobile dashboard for synthetic flexible integer tasks only."""
import html,http.server,json,os,secrets,threading,urllib.parse,uuid
import dashboard,flexible,live_flexible,pilot,text_tasks,file_tasks

class Server(dashboard.Dashboard):
    def __init__(self,address,root,allowed_hosts,planner_factory=None):
        http.server.ThreadingHTTPServer.__init__(self,address,Handler)
        self.root=root;self.allowed_hosts=set(allowed_hosts)
        self.csrf=secrets.token_urlsafe(32);self.nonce=secrets.token_urlsafe(24)
        self.owner=uuid.uuid4().hex
        self.worker=threading.Lock()
        self.planner_factory=planner_factory or (lambda:live_flexible.FreePlanner(root,root/"runtime/node_modules/.bin/opencode",synthetic_confirmed=True))
        db=live_flexible.open_queue(root)
        try:file_tasks.recover(db,root,self.owner)
        finally:db.close()

class Handler(dashboard.Handler):
    def do_GET(self):
        if not self.host_ok():return self.reply(403)
        if self.path!="/":return self.reply(404)
        db=live_flexible.open_queue(self.server.root)
        try:
            tasks=[flexible.status(db,row[0]) for row in db.execute("SELECT id FROM flexible ORDER BY rowid DESC LIMIT 20")]
        finally:db.close()
        entries="".join("<article><b>"+html.escape(t["phase"])+"</b><p>"+html.escape(t["spec"]["goal"])+"</p><pre>"+html.escape(json.dumps(t["history"],ensure_ascii=False,indent=2))+"</pre></article>" for t in tasks)
        csrf=html.escape(self.server.csrf);nonce=html.escape(self.server.nonce)
        self.reply(200,f'''<!doctype html><html lang="he" dir="rtl"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Agent Cloud Pilot</title><style>body{{font:18px system-ui;max-width:640px;margin:auto;padding:20px;background:#161b22;color:#e6edf3}}textarea,button{{display:block;width:100%;box-sizing:border-box;padding:14px;font:inherit;margin:12px 0}}article{{border:1px solid #65758b;border-radius:12px;padding:12px;margin:12px 0}}pre{{white-space:pre-wrap;overflow-wrap:anywhere;font-size:14px}}</style><h1>משימות ניסוי</h1><p>נתונים מלאכותיים בלבד. שינוי קבצים נעשה תחת תיקיית המשימה ובפעולות טקסט מוגבלות. המידע נשלח למודל חיצוני.</p><form method="post"><input type="hidden" name="csrf" value="{csrf}"><input type="hidden" name="nonce" value="{nonce}"><label>סוג משימה<select name="kind"><option value="integer">חישוב</option><option value="text">טקסט</option><option value="files">קבצים מלאכותיים</option></select></label><label>מטרה<textarea name="goal" maxlength="500" required></textarea></label><label>דוגמאות קלט ופלט JSON או קבצים JSON<textarea dir="ltr" name="cases" maxlength="4000" required placeholder='[["hello","HELLO"], ["world","WORLD"]]'></textarea></label><label><input type="checkbox" name="synthetic" value="yes" required> הנתונים מלאכותיים</label><button>צור והפעל</button></form><a href="/">רענן</a><h2>התקדמות</h2>{entries}</html>''')
    def do_POST(self):
        if not self.host_ok() or self.path!="/":return self.reply(403)
        try:
            n=int(self.headers.get("Content-Length","0"))
            if not 0<n<=10000 or self.headers.get_content_type()!="application/x-www-form-urlencoded":return self.reply(400)
            q=urllib.parse.parse_qs(self.rfile.read(n).decode(),strict_parsing=True,max_num_fields=6)
            if set(q)!={"csrf","nonce","goal","cases","synthetic","kind"} or any(len(v)!=1 for v in q.values()):return self.reply(400)
            if not secrets.compare_digest(q["csrf"][0],self.server.csrf) or q["synthetic"]!=["yes"]:return self.reply(403)
            if not self.server.worker.acquire(blocking=False):return self.reply(409,"Busy")
            started=False
            try:
                if not secrets.compare_digest(q["nonce"][0],self.server.nonce):return self.reply(409,"Replay refused")
                payload=json.loads(q["cases"][0])
                if q["kind"]!=["files"] and (not isinstance(payload,list) or any(not isinstance(c,list) or len(c)!=2 for c in payload)):return self.reply(400)
                db=live_flexible.open_queue(self.server.root)
                try:
                    if q["kind"]==["integer"]:tid=flexible.submit(db,q["goal"][0],payload)
                    elif q["kind"]==["text"]:tid=text_tasks.submit(db,q["goal"][0],payload)
                    elif q["kind"]==["files"]:tid=file_tasks.submit(db,q["goal"][0],payload)
                    else:return self.reply(400)
                finally:db.close()
                self.server.nonce=secrets.token_urlsafe(24)
                threading.Thread(target=self.execute,args=(tid,),daemon=True).start()
                started=True
            finally:
                if not started:self.server.worker.release()
        except (ValueError,TypeError,KeyError,UnicodeError):return self.reply(400)
        return self.reply(303,redirect=True)
    def execute(self,tid):
        db=None
        try:
            db=live_flexible.open_queue(self.server.root)
            def ask(phase,data):
                if not hasattr(ask,"planner"):ask.planner=self.server.planner_factory()
                return ask.planner.ask(phase,data)
            kind=flexible.status(db,tid)['spec'].get('kind')
            runner=file_tasks.run if kind=='files' else (text_tasks.run if kind=='text' else flexible.run)
            if kind=='files':runner(db,tid,ask,self.server.root,self.server.owner)
            else:runner(db,tid,ask)
        except Exception:pass
        finally:
            if db is not None:db.close()
            self.server.worker.release()

if __name__=="__main__":
    os.umask(0o077)
    if os.environ.get("CODESPACES")!="true" or os.getuid()==0 or os.environ.get("PILOT_PRIVATE_PORT_CONFIRMED")!="1":raise SystemExit("Private Codespaces confirmation required")
    host=f'{os.environ["CODESPACE_NAME"]}-8765.{os.environ["GITHUB_CODESPACES_PORT_FORWARDING_DOMAIN"]}'
    s=Server(("127.0.0.1",8765),pilot.DEFAULT_ROOT,(host,"127.0.0.1:8765","localhost:8765"))
    print("Private flexible dashboard: https://"+host,flush=True)
    s.serve_forever()
